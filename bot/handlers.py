import io
import logging
from collections.abc import Callable

import messages
from bot.api import TelegramAPI
from bot.keyboards import KeyboardBuilder
from bot.models import CallbackEvent, ParsedUpdate, PrivateMessage, UserRecord
from bot.storage import CurriculumStore, UserStore
from settings import Settings

logger = logging.getLogger(__name__)

TranscriptProcessor = Callable[[io.BytesIO], tuple[str, bool]]

COPY_MESSAGES_BATCH_SIZE = 100
CONFIRM_CALLBACK_DATA = "confirm_send"
STATE_SEND_HISTORY = "send_history"
PDF_MIME_TYPE = "application/pdf"


def _is_pdf(file_name: str, mime_type: str) -> bool:
    return mime_type == PDF_MIME_TYPE or file_name.lower().endswith(".pdf")


class BotHandler:
    def __init__(
        self,
        settings: Settings,
        api: TelegramAPI,
        users: UserStore,
        curriculum: CurriculumStore,
        keyboards: KeyboardBuilder,
        process_transcript: TranscriptProcessor,
    ) -> None:
        self._settings = settings
        self._api = api
        self._users = users
        self._curriculum = curriculum
        self._keyboards = keyboards
        self._process_transcript = process_transcript

    def handle_update(self, event: ParsedUpdate) -> None:
        if isinstance(event, PrivateMessage):
            self._handle_private_message(event)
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

        if user.state == STATE_SEND_HISTORY:
            self._handle_transcript_submission(event, user.path)
            return

        if not event.text:
            self._ask_confirm_forward(event.chat_id, event.message_id)
            return

        if event.text == "/history":
            self._users.update_state(user.chat_id, STATE_SEND_HISTORY)
            self._api.send_message(
                chat_id=user.chat_id,
                text=messages.SEND_TRANSCRIPT_PROMPT,
            )
            return

        if self._handle_navigation(user, event.text):
            return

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

        self._api.forward_message(
            chat_id=self._settings.msgs_group_id,
            from_chat_id=event.chat_id,
            message_id=event.message_id,
        )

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
            self._api.forward_message(
                chat_id=self._settings.msgs_group_id,
                from_chat_id=event.chat_id,
                message_id=event.message_id,
            )
            self._api.send_message(
                chat_id=event.chat_id,
                text=messages.MSG_SENT,
                reply_to_message_id=event.message_id,
            )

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
