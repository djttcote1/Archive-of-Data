import html
import io
import logging
import time
from collections.abc import Callable

import messages
from bot.api import TelegramAPI, TelegramAPIError
from bot.keyboards import KeyboardBuilder
from bot.models import (
    CallbackEvent,
    GroupReplyMessage,
    ParsedUpdate,
    PrivateMessage,
    UserRecord,
)
from bot.storage import (
    CurriculumStore,
    ForwardedMessageStore,
    SubmissionStore,
    UserStore,
)
from settings import Settings

logger = logging.getLogger(__name__)

TranscriptProcessor = Callable[[io.BytesIO], tuple[str, bool]]

COPY_MESSAGES_BATCH_SIZE = 100
CONFIRM_CALLBACK_DATA = "confirm_send"
STATE_SEND_HISTORY = "send_history"
PDF_MIME_TYPE = "application/pdf"
STATE_CHOOSE_SUBJECT = "choose_subject"
STATE_UPLOAD_PREFIX = "upload:"
STATE_BROADCAST = "broadcast"
CALLBACK_APPROVE_PREFIX = "sub_ok:"
CALLBACK_REJECT_PREFIX = "sub_no:"
CALLBACK_BROADCAST_SEND = "broadcast_send"
CALLBACK_BROADCAST_CANCEL = "broadcast_cancel"
CALLBACK_RESET_ALL_SEND = "reset_all_send"
CALLBACK_RESET_ALL_CANCEL = "reset_all_cancel"
BROADCAST_DELAY_SECONDS = 0.04


def _is_pdf(file_name: str, mime_type: str) -> bool:
    return mime_type == PDF_MIME_TYPE or file_name.lower().endswith(".pdf")


def _parse_submission_id(data: str, prefix: str) -> int | None:
    raw_id = data.removeprefix(prefix)
    try:
        sub_id = int(raw_id)
    except ValueError:
        return None
    return sub_id if sub_id > 0 else None


class BotHandler:
    def __init__(
        self,
        settings: Settings,
        api: TelegramAPI,
        users: UserStore,
        curriculum: CurriculumStore,
        submissions: SubmissionStore,
        keyboards: KeyboardBuilder,
        process_transcript: TranscriptProcessor,
        forwarded_messages: ForwardedMessageStore | None = None,
    ) -> None:
        self._settings = settings
        self._api = api
        self._users = users
        self._curriculum = curriculum
        self._submissions = submissions
        self._forwarded_messages = forwarded_messages
        self._keyboards = keyboards
        self._process_transcript = process_transcript

    def handle_update(self, event: ParsedUpdate) -> None:
        if isinstance(event, PrivateMessage):
            self._handle_private_message(event)
        elif isinstance(event, GroupReplyMessage):
            self._handle_group_reply(event)
        else:
            self._handle_callback(event)

    def _handle_private_message(self, event: PrivateMessage) -> None:
        user, is_first_time = self._users.upsert_user(
            chat_id=event.chat_id,
            full_name=event.full_name,
            username=event.username,
        )

        if is_first_time:
            self._api.send_message(chat_id=user.chat_id, text=messages.WELCOME_MSG)
            self._open_menu(user.chat_id, ())
            return

        if event.text.startswith("/start"):
            self._users.reset_user(user.chat_id)
            self._open_menu(user.chat_id, ())
            return

        if event.text == messages.STOP_COMMAND and user.state.startswith(
            STATE_UPLOAD_PREFIX
        ):
            self._users.update_state(user.chat_id, "")
            self._api.send_message(
                chat_id=user.chat_id,
                text=messages.SUBMISSION_COMPLETE_MSG,
            )
            self._open_menu(user.chat_id, user.path)
            return

        if user.state.startswith(STATE_UPLOAD_PREFIX):
            self._handle_volunteer_upload(event, user)
            return

        if user.state == STATE_CHOOSE_SUBJECT and self._handle_subject_selection(
            user, event.text
        ):
            return

        if user.state == STATE_BROADCAST:
            self._handle_broadcast_draft(event, user)
            return

        if user.state == STATE_SEND_HISTORY:
            self._handle_transcript_submission(event, user.path)
            return

        if not event.text:
            if user.state == STATE_CHOOSE_SUBJECT:
                self._users.update_state(user.chat_id, "")
            self._ask_confirm_forward(event.chat_id, event.message_id)
            return

        if event.text == "/history":
            self._users.update_state(user.chat_id, STATE_SEND_HISTORY)
            self._api.send_message(
                chat_id=user.chat_id,
                text=messages.SEND_TRANSCRIPT_PROMPT,
            )
            return

        if event.text == "/add_subject":
            self._start_add_subject_flow(user)
            return

        if event.text == "/broadcast" and user.chat_id == self._settings.admin_id:
            self._users.update_state(user.chat_id, STATE_BROADCAST)
            self._api.send_message(
                chat_id=user.chat_id,
                text=messages.BROADCAST_PROMPT,
            )
            return

        if event.text == "/reset_all" and user.chat_id == self._settings.admin_id:
            if user.state == STATE_CHOOSE_SUBJECT:
                self._users.update_state(user.chat_id, "")
            self._ask_confirm_reset_all(user.chat_id, event.message_id)
            return

        if self._handle_navigation(user, event.text):
            if user.state == STATE_CHOOSE_SUBJECT:
                self._users.update_state(user.chat_id, "")
            return

        if user.state == STATE_CHOOSE_SUBJECT:
            self._users.update_state(user.chat_id, "")
        self._ask_confirm_forward(event.chat_id, event.message_id)

    def _handle_navigation(self, user: UserRecord, text: str) -> bool:
        if text == messages.MAIN_MENU_BUTTON and user.path:
            self._users.update_path(user.chat_id, ())
            self._open_menu(user.chat_id, ())
            return True

        if text not in self._keyboards.get_menu_options(user.path):
            return False

        next_path = (*user.path, text)
        node = self._curriculum.get_node(next_path)

        if isinstance(node, str):
            self._send_course_messages(user.chat_id, node)
            return True

        if isinstance(node, dict):
            self._users.update_path(user.chat_id, next_path)
            self._open_menu(user.chat_id, next_path)
            return True

        return False

    def _handle_transcript_submission(
        self,
        event: PrivateMessage,
        current_path: tuple[str, ...],
    ) -> None:
        doc = event.document
        if doc is None:
            self._api.send_message(
                chat_id=event.chat_id,
                text=messages.NO_FILE_SENT_MSG,
            )
            return

        if not _is_pdf(doc.file_name, doc.mime_type):
            self._api.send_message(
                chat_id=event.chat_id,
                text=messages.NOT_PDF_MSG,
            )
            return

        pdf_stream = self._api.download_file(doc.file_id)
        if pdf_stream is None:
            self._api.send_message(
                chat_id=event.chat_id,
                text=messages.DOWNLOAD_FAILED_MSG,
            )
            return

        group_msg_id = self._api.forward_message(
            chat_id=self._settings.msgs_group_id,
            from_chat_id=event.chat_id,
            message_id=event.message_id,
        )
        if self._forwarded_messages is not None:
            self._forwarded_messages.save(group_msg_id, event.chat_id, event.message_id)

        try:
            reply_text, is_html = self._process_transcript(pdf_stream)
        except Exception as exc:
            logger.exception(
                "Transcript processing failed for chat_id=%s", event.chat_id
            )
            self._api.send_message(
                chat_id=self._settings.msgs_group_id,
                text=f"{messages.ADMIN_TRANSCRIPT_ERROR_MSG}\n({type(exc).__name__})",
            )
            self._api.send_message(
                chat_id=event.chat_id,
                text=messages.TRANSCRIPT_ERROR_MSG,
            )
            return

        self._api.send_message(
            chat_id=event.chat_id,
            text=reply_text,
            html=is_html,
        )
        if is_html:
            self._users.update_state(event.chat_id, "")
            self._open_menu(event.chat_id, current_path)

    def _handle_callback(self, event: CallbackEvent) -> None:
        if event.data == CONFIRM_CALLBACK_DATA:
            target_msg_id = event.reply_to_message_id or event.message_id
            group_msg_id = self._api.forward_message(
                chat_id=self._settings.msgs_group_id,
                from_chat_id=event.chat_id,
                message_id=target_msg_id,
            )
            if self._forwarded_messages is not None:
                self._forwarded_messages.save(
                    group_msg_id, event.chat_id, target_msg_id
                )
            self._api.edit_message_reply_markup(
                chat_id=event.chat_id,
                message_id=event.message_id,
                reply_markup=None,
            )
            self._api.send_message(
                chat_id=event.chat_id,
                text=messages.MSG_SENT,
                reply_to_message_id=target_msg_id,
            )
            self._api.answer_callback_query(event.callback_query_id)
            return

        if event.data == CALLBACK_BROADCAST_SEND:
            self._handle_broadcast_send(event)
            return

        if event.data == CALLBACK_BROADCAST_CANCEL:
            self._handle_broadcast_cancel(event)
            return

        if event.data == CALLBACK_RESET_ALL_SEND:
            self._handle_reset_all_send(event)
            return

        if event.data == CALLBACK_RESET_ALL_CANCEL:
            self._handle_reset_all_cancel(event)
            return

        if event.data.startswith(CALLBACK_APPROVE_PREFIX):
            self._handle_submission_approval(event)
            return

        if event.data.startswith(CALLBACK_REJECT_PREFIX):
            self._handle_submission_rejection(event)
            return

        self._api.answer_callback_query(event.callback_query_id)

    def _send_course_messages(self, chat_id: str, course_code: str) -> None:
        message_ids = self._curriculum.get_message_ids(course_code)
        if not message_ids:
            self._api.send_message(chat_id=chat_id, text=messages.NO_DATA_EXIST_MSG)
            return

        for i in range(0, len(message_ids), COPY_MESSAGES_BATCH_SIZE):
            batch = list(message_ids[i : i + COPY_MESSAGES_BATCH_SIZE])
            self._api.copy_messages(
                chat_id=chat_id,
                from_chat_id=self._settings.source_channel_id,
                message_ids=batch,
            )

    def _open_menu(self, chat_id: str, path: tuple[str, ...]) -> None:
        self._api.send_message(
            chat_id=chat_id,
            text=messages.OPEN_MENU_MSG,
            reply_markup=self._keyboards.build_menu(path),
        )

    def _ask_confirm_forward(self, chat_id: str, message_id: int) -> None:
        inline_markup = self._keyboards.build_confirm_inline(
            label=messages.CONFIRM_SEND_BUTTON,
            callback_data=CONFIRM_CALLBACK_DATA,
        )
        self._api.send_message(
            chat_id=chat_id,
            text=messages.SEND_MSG_TO_ADMIN,
            reply_markup=inline_markup,
            reply_to_message_id=message_id,
        )

    def _start_add_subject_flow(self, user: UserRecord) -> None:
        options = self._keyboards.get_menu_options(user.path)
        has_subjects = any(
            isinstance(self._curriculum.get_node((*user.path, opt)), str)
            for opt in options
        )

        if not has_subjects:
            self._api.send_message(
                chat_id=user.chat_id,
                text=messages.ADD_SUBJECT_INVALID_MENU,
            )
            return

        self._users.update_state(user.chat_id, STATE_CHOOSE_SUBJECT)
        self._api.send_message(
            chat_id=user.chat_id,
            text=messages.ADD_SUBJECT_CHOOSE_PROMPT,
            html=True,
        )

    def _handle_subject_selection(self, user: UserRecord, subject_name: str) -> bool:
        next_path = (*user.path, subject_name)
        node = self._curriculum.get_node(next_path)

        if not isinstance(node, str):
            return False

        course_code = node
        # حفظ كود المادة واسمها العربي معاً في حالة المستخدم
        self._users.update_state(
            user.chat_id, f"{STATE_UPLOAD_PREFIX}{course_code}:{subject_name}"
        )

        stop_keyboard = self._keyboards.build_stop_keyboard()
        self._api.send_message(
            chat_id=user.chat_id,
            text=messages.UPLOADING_FILES_INSTRUCTIONS.format(
                subject_name=html.escape(subject_name),
                course_code=html.escape(course_code),
                stop_command=html.escape(messages.STOP_COMMAND),
            ),
            reply_markup=stop_keyboard,
            html=True,
        )
        return True

    def _handle_volunteer_upload(self, event: PrivateMessage, user: UserRecord) -> None:
        state_payload = user.state.removeprefix(STATE_UPLOAD_PREFIX)
        if ":" in state_payload:
            course_code, subject_name = state_payload.split(":", 1)
        else:
            course_code, subject_name = state_payload, state_payload

        copied_msg_id = self._api.copy_message(
            chat_id=self._settings.msgs_group_id,
            from_chat_id=event.chat_id,
            message_id=event.message_id,
        )
        if self._forwarded_messages is not None:
            self._forwarded_messages.save(
                copied_msg_id, event.chat_id, event.message_id
            )

        sub_id = self._submissions.create_submission(
            contributor_id=event.chat_id,
            course_code=course_code,
            subject_name=subject_name,
            user_message_id=event.message_id,
            admin_message_id=copied_msg_id,
        )

        review_markup = self._keyboards.build_review_inline(
            approve_label=messages.APPROVE_SUBMISSION_BUTTON,
            approve_data=f"{CALLBACK_APPROVE_PREFIX}{sub_id}",
            reject_label=messages.REJECT_SUBMISSION_BUTTON,
            reject_data=f"{CALLBACK_REJECT_PREFIX}{sub_id}",
        )
        self._api.send_message(
            chat_id=self._settings.msgs_group_id,
            text=messages.ADMIN_SUBMISSION_CAPTION.format(
                subject_name=html.escape(subject_name),
                course_code=html.escape(course_code),
                sender_name=html.escape(event.full_name or "بدون اسم"),
                username=html.escape(event.username or "لا يوجد"),
                chat_id=html.escape(event.chat_id),
                submission_id=sub_id,
            ),
            reply_markup=review_markup,
            reply_to_message_id=copied_msg_id,
            html=True,
        )

    def _handle_group_reply(self, event: GroupReplyMessage) -> None:
        if event.is_bot or event.chat_id != self._settings.msgs_group_id:
            return

        target: tuple[str, int | None] | None = None
        if self._forwarded_messages is not None:
            saved = self._forwarded_messages.get(event.reply_to_message_id)
            if saved is not None:
                target = saved

        if target is None and event.forwarded_user_id:
            target = (event.forwarded_user_id, None)

        if target is None:
            return

        target_chat_id, target_msg_id = target
        try:
            self._api.copy_message(
                chat_id=target_chat_id,
                from_chat_id=event.chat_id,
                message_id=event.message_id,
                reply_to_message_id=target_msg_id,
            )
        except TelegramAPIError as exc:
            logger.warning(
                "Failed to deliver admin reply from msg_id=%s to chat_id=%s: %s",
                event.message_id,
                target_chat_id,
                exc,
            )
            self._api.send_message(
                chat_id=event.chat_id,
                text=messages.ADMIN_REPLY_FAILED,
                reply_to_message_id=event.message_id,
            )
            return

        self._api.send_message(
            chat_id=event.chat_id,
            text=messages.ADMIN_REPLY_SENT,
            reply_to_message_id=event.message_id,
        )

    def _handle_broadcast_draft(self, event: PrivateMessage, user: UserRecord) -> None:
        self._users.update_state(user.chat_id, "")
        if user.chat_id != self._settings.admin_id:
            self._ask_confirm_forward(event.chat_id, event.message_id)
            return

        user_count = len(self._users.get_all_chat_ids())
        if user_count == 0:
            self._api.send_message(
                chat_id=user.chat_id,
                text=messages.BROADCAST_NO_USERS_MSG,
            )
            return

        markup = self._keyboards.build_review_inline(
            approve_label=messages.BROADCAST_CONFIRM_BUTTON,
            approve_data=CALLBACK_BROADCAST_SEND,
            reject_label=messages.BROADCAST_CANCEL_BUTTON,
            reject_data=CALLBACK_BROADCAST_CANCEL,
        )
        self._api.send_message(
            chat_id=user.chat_id,
            text=messages.BROADCAST_CONFIRM_PROMPT.format(count=user_count),
            reply_markup=markup,
            reply_to_message_id=event.message_id,
            html=True,
        )

    def _handle_broadcast_cancel(self, event: CallbackEvent) -> None:
        if event.chat_id != self._settings.admin_id:
            logger.warning(
                "Rejected unauthorized broadcast cancel from chat_id=%s", event.chat_id
            )
            self._api.answer_callback_query(event.callback_query_id)
            return

        self._api.edit_message_reply_markup(
            chat_id=event.chat_id,
            message_id=event.message_id,
            reply_markup=None,
        )
        self._api.send_message(
            chat_id=event.chat_id,
            text=messages.BROADCAST_CANCELLED_MSG,
        )
        self._api.answer_callback_query(event.callback_query_id)

    def _handle_broadcast_send(self, event: CallbackEvent) -> None:
        if event.chat_id != self._settings.admin_id:
            logger.warning(
                "Rejected unauthorized broadcast send from chat_id=%s", event.chat_id
            )
            self._api.answer_callback_query(event.callback_query_id)
            return

        target_msg_id = event.reply_to_message_id
        try:
            self._api.edit_message_reply_markup(
                chat_id=event.chat_id,
                message_id=event.message_id,
                reply_markup=None,
            )
        except TelegramAPIError as exc:
            if "message is not modified" in str(exc).lower():
                self._api.answer_callback_query(event.callback_query_id)
                return
            raise
        self._api.answer_callback_query(event.callback_query_id)

        if target_msg_id is None:
            return

        chat_ids = self._users.get_all_chat_ids()
        if not chat_ids:
            self._api.send_message(
                chat_id=event.chat_id,
                text=messages.BROADCAST_NO_USERS_MSG,
            )
            return

        sent = 0
        failed = 0
        for idx, target_chat_id in enumerate(chat_ids):
            if idx > 0 and BROADCAST_DELAY_SECONDS > 0:
                time.sleep(BROADCAST_DELAY_SECONDS)
            try:
                self._api.copy_message(
                    chat_id=target_chat_id,
                    from_chat_id=event.chat_id,
                    message_id=target_msg_id,
                )
                sent += 1
            except TelegramAPIError as exc:
                failed += 1
                logger.warning(
                    "Broadcast delivery failed for chat_id=%s: %s",
                    target_chat_id,
                    exc,
                )

        self._api.send_message(
            chat_id=event.chat_id,
            text=messages.BROADCAST_DONE_MSG.format(
                total=len(chat_ids),
                sent=sent,
                failed=failed,
            ),
            reply_to_message_id=target_msg_id,
        )

    def _ask_confirm_reset_all(self, chat_id: str, message_id: int) -> None:
        user_count = len(self._users.get_all_chat_ids())
        if user_count == 0:
            self._api.send_message(
                chat_id=chat_id,
                text=messages.BROADCAST_NO_USERS_MSG,
            )
            return

        markup = self._keyboards.build_review_inline(
            approve_label=messages.RESET_ALL_CONFIRM_BUTTON,
            approve_data=CALLBACK_RESET_ALL_SEND,
            reject_label=messages.RESET_ALL_CANCEL_BUTTON,
            reject_data=CALLBACK_RESET_ALL_CANCEL,
        )
        self._api.send_message(
            chat_id=chat_id,
            text=messages.RESET_ALL_CONFIRM_PROMPT.format(count=user_count),
            reply_markup=markup,
            reply_to_message_id=message_id,
            html=True,
        )

    def _handle_reset_all_cancel(self, event: CallbackEvent) -> None:
        if event.chat_id != self._settings.admin_id:
            logger.warning(
                "Rejected unauthorized reset_all cancel from chat_id=%s", event.chat_id
            )
            self._api.answer_callback_query(event.callback_query_id)
            return

        self._api.edit_message_reply_markup(
            chat_id=event.chat_id,
            message_id=event.message_id,
            reply_markup=None,
        )
        self._api.send_message(
            chat_id=event.chat_id,
            text=messages.RESET_ALL_CANCELLED_MSG,
        )
        self._api.answer_callback_query(event.callback_query_id)

    def _handle_reset_all_send(self, event: CallbackEvent) -> None:
        if event.chat_id != self._settings.admin_id:
            logger.warning(
                "Rejected unauthorized reset_all send from chat_id=%s", event.chat_id
            )
            self._api.answer_callback_query(event.callback_query_id)
            return

        try:
            self._api.edit_message_reply_markup(
                chat_id=event.chat_id,
                message_id=event.message_id,
                reply_markup=None,
            )
        except TelegramAPIError as exc:
            if "message is not modified" in str(exc).lower():
                self._api.answer_callback_query(event.callback_query_id)
                return
            raise
        self._api.answer_callback_query(event.callback_query_id)

        chat_ids = self._users.get_all_chat_ids()
        if not chat_ids:
            self._api.send_message(
                chat_id=event.chat_id,
                text=messages.BROADCAST_NO_USERS_MSG,
            )
            return

        self._users.reset_all_users()

        sent = 0
        failed = 0
        for idx, target_chat_id in enumerate(chat_ids):
            if idx > 0 and BROADCAST_DELAY_SECONDS > 0:
                time.sleep(BROADCAST_DELAY_SECONDS)
            try:
                self._open_menu(target_chat_id, ())
                sent += 1
            except TelegramAPIError as exc:
                failed += 1
                logger.warning(
                    "Reset-all menu delivery failed for chat_id=%s: %s",
                    target_chat_id,
                    exc,
                )

        self._api.send_message(
            chat_id=event.chat_id,
            text=messages.RESET_ALL_DONE_MSG.format(
                total=len(chat_ids),
                sent=sent,
                failed=failed,
            ),
            reply_to_message_id=event.reply_to_message_id,
        )

    def _is_authorized_review_callback(self, event: CallbackEvent) -> bool:
        if event.chat_id != self._settings.msgs_group_id:
            logger.warning(
                "Rejected unauthorized review callback from chat_id=%s", event.chat_id
            )
            return False
        return True

    def _handle_submission_approval(self, event: CallbackEvent) -> None:
        if not self._is_authorized_review_callback(event):
            self._api.answer_callback_query(event.callback_query_id)
            return

        sub_id = _parse_submission_id(event.data, CALLBACK_APPROVE_PREFIX)
        if sub_id is None:
            logger.warning("Malformed approval callback_data=%r", event.data)
            self._api.answer_callback_query(event.callback_query_id)
            return

        sub = self._submissions.claim_pending_submission(sub_id, "approving")
        if sub is None:
            self._api.answer_callback_query(event.callback_query_id)
            return

        try:
            new_channel_msg_id = self._api.copy_message(
                chat_id=self._settings.source_channel_id,
                from_chat_id=self._settings.msgs_group_id,
                message_id=sub.admin_message_id,
            )
        except Exception:
            self._submissions.update_status(sub_id, "pending")
            raise

        self._curriculum.add_course_message(sub.course_code, new_channel_msg_id)
        self._submissions.update_status(sub_id, "approved")

        self._api.edit_message_reply_markup(
            chat_id=event.chat_id,
            message_id=event.message_id,
            reply_markup=None,
        )

        self._api.send_message(
            chat_id=sub.contributor_id,
            text=messages.SUBMISSION_APPROVED_USER_NOTIFICATION.format(
                course_code=html.escape(sub.subject_name or sub.course_code)
            ),
            reply_to_message_id=sub.user_message_id,
            html=True,
        )
        self._api.answer_callback_query(event.callback_query_id)

    def _handle_submission_rejection(self, event: CallbackEvent) -> None:
        if not self._is_authorized_review_callback(event):
            self._api.answer_callback_query(event.callback_query_id)
            return

        sub_id = _parse_submission_id(event.data, CALLBACK_REJECT_PREFIX)
        if sub_id is None:
            logger.warning("Malformed rejection callback_data=%r", event.data)
            self._api.answer_callback_query(event.callback_query_id)
            return

        sub = self._submissions.claim_pending_submission(sub_id, "rejected")
        if sub is None:
            self._api.answer_callback_query(event.callback_query_id)
            return

        self._api.edit_message_reply_markup(
            chat_id=event.chat_id,
            message_id=event.message_id,
            reply_markup=None,
        )

        self._api.send_message(
            chat_id=sub.contributor_id,
            text=f"تم رفض الملف ده لمادة {sub.subject_name} ❌",
            reply_to_message_id=sub.user_message_id,
        )
        self._api.answer_callback_query(event.callback_query_id)
