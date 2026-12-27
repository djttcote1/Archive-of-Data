import io
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import messages
from bot.api import TelegramAPIError
from bot.handlers import BotHandler
from bot.keyboards import KeyboardBuilder
from bot.models import CallbackEvent, DocumentInfo, GroupReplyMessage, PrivateMessage
from bot.storage import (
    CurriculumStore,
    ForwardedMessageStore,
    SubmissionStore,
    UserStore,
    init_db,
)
from settings import Settings


def _setup_handler(tmp_path: Path) -> tuple[BotHandler, MagicMock, UserStore, CurriculumStore]:
    data_dir = tmp_path / "Data"
    data_dir.mkdir(parents=True, exist_ok=True)
    map_file = data_dir / "Map.json"
    map_file.write_text(
        json.dumps({"Level 1": {"Physics": "PHYS101"}}),
        encoding="utf-8",
    )
    db_path = data_dir / "bot.db"
    init_db(db_path)

    settings = Settings(
        bot_token="123:ABC",
        admin_id="999",
        source_channel_id="-1001",
        msgs_group_id="-1002",
        data_dir=data_dir,
    )
    users = UserStore(db_path)
    curriculum = CurriculumStore(map_file, db_path)
    submissions = SubmissionStore(db_path)
    forwarded_messages = ForwardedMessageStore(db_path)
    keyboards = KeyboardBuilder(
        curriculum=curriculum,
        nav_buttons=(messages.MAIN_MENU_BUTTON,),
        emojis=(),
    )
    api = MagicMock()
    process_transcript = MagicMock(return_value=("<b>GPA: 3.500</b>", True))

    handler = BotHandler(
        settings=settings,
        api=api,
        users=users,
        curriculum=curriculum,
        submissions=submissions,
        keyboards=keyboards,
        process_transcript=process_transcript,
        forwarded_messages=forwarded_messages,
    )
    return handler, api, users, curriculum


def test_first_time_user_receives_welcome_and_root_menu(tmp_path: Path) -> None:
    handler, api, _, _ = _setup_handler(tmp_path)
    msg = PrivateMessage(
        chat_id="100",
        message_id=1,
        text="/start",
        full_name="Ali",
        username="ali",
        document=None,
    )
    handler.handle_update(msg)

    assert api.send_message.call_count == 2
    assert api.send_message.call_args_list[0].kwargs["text"] == messages.WELCOME_MSG


def test_navigation_and_course_delivery(tmp_path: Path) -> None:
    handler, api, users, curriculum = _setup_handler(tmp_path)
    curriculum.add_course_message("PHYS101", 555)

    # First message registers user
    handler.handle_update(
        PrivateMessage("100", 1, "/start", "Ali", "ali", None)
    )
    api.reset_mock()

    # Navigate into Level 1
    handler.handle_update(
        PrivateMessage("100", 2, "Level 1", "Ali", "ali", None)
    )
    user = users.get_user("100")
    assert user is not None and user.path == ("Level 1",)

    # Select Physics -> copies message 555
    handler.handle_update(
        PrivateMessage("100", 3, "Physics", "Ali", "ali", None)
    )
    api.copy_messages.assert_called_once_with(
        chat_id="100",
        from_chat_id="-1001",
        message_ids=[555],
    )


def test_pdf_transcript_processing(tmp_path: Path) -> None:
    handler, api, _, _ = _setup_handler(tmp_path)
    api.download_file.return_value = io.BytesIO(b"%PDF-1.4")
    api.forward_message.return_value = 42

    handler.handle_update(PrivateMessage("100", 1, "/start", "Ali", "ali", None))
    api.reset_mock()

    pdf_msg = PrivateMessage(
        chat_id="100",
        message_id=2,
        text="",
        full_name="Ali",
        username="ali",
        document=DocumentInfo(
            file_id="file_123",
            file_name="transcript.pdf",
            mime_type="application/pdf",
        ),
    )
    handler._handle_transcript_submission(pdf_msg, ())

    api.download_file.assert_called_once_with("file_123")
    assert any(
        call.kwargs.get("text") == "<b>GPA: 3.500</b>" and call.kwargs.get("html") is True
        for call in api.send_message.call_args_list
    )


def test_volunteer_upload_escapes_html(tmp_path: Path) -> None:
    handler, api, users, _ = _setup_handler(tmp_path)
    api.copy_message.return_value = 900

    handler.handle_update(PrivateMessage("100", 1, "/start", "Ali <3", "a&b", None))
    handler.handle_update(PrivateMessage("100", 2, "Level 1", "Ali <3", "a&b", None))
    handler.handle_update(
        PrivateMessage("100", 3, "/add_subject", "Ali <3", "a&b", None)
    )
    handler.handle_update(PrivateMessage("100", 4, "Physics", "Ali <3", "a&b", None))
    api.reset_mock()

    handler.handle_update(
        PrivateMessage(
            "100",
            5,
            "",
            "Ali <3",
            "a&b",
            DocumentInfo("doc_1", "notes.pdf", "application/pdf"),
        )
    )

    caption_call = api.send_message.call_args_list[0]
    assert "Ali &lt;3" in caption_call.kwargs["text"]
    assert "a&amp;b" in caption_call.kwargs["text"]
    assert caption_call.kwargs["html"] is True

    handler.handle_update(PrivateMessage("100", 6, "/stop", "Ali <3", "a&b", None))
    user = users.get_user("100")
    assert user is not None and user.state == ""


def test_submission_callbacks_require_admin_group_and_handle_errors(
    tmp_path: Path,
) -> None:
    handler, api, _, curriculum = _setup_handler(tmp_path)
    api.copy_message.side_effect = [900, RuntimeError("telegram down"), 777]

    handler.handle_update(PrivateMessage("100", 1, "/start", "Ali", "ali", None))
    handler.handle_update(PrivateMessage("100", 2, "Level 1", "Ali", "ali", None))
    handler.handle_update(PrivateMessage("100", 3, "/add_subject", "Ali", "ali", None))
    handler.handle_update(PrivateMessage("100", 4, "Physics", "Ali", "ali", None))
    handler.handle_update(PrivateMessage("100", 5, "file", "Ali", "ali", None))
    api.reset_mock()

    # Unauthorized chat cannot approve
    handler.handle_update(CallbackEvent("cb_bad", "100", 10, None, "sub_ok:1"))
    assert curriculum.get_message_ids("PHYS101") == ()
    api.copy_message.assert_not_called()

    # Malformed callback ID does not raise
    handler.handle_update(CallbackEvent("cb_mal", "-1002", 10, None, "sub_ok:abc"))
    api.copy_message.assert_not_called()

    # Failed copy_message reverts status to pending so retry succeeds
    try:
        handler.handle_update(CallbackEvent("cb_fail", "-1002", 10, None, "sub_ok:1"))
    except RuntimeError:
        pass
    assert curriculum.get_message_ids("PHYS101") == ()

    # Retry succeeds and publishes once
    handler.handle_update(CallbackEvent("cb_ok", "-1002", 10, None, "sub_ok:1"))
    assert curriculum.get_message_ids("PHYS101") == (777,)

    # Second click is a no-op
    api.reset_mock()
    handler.handle_update(CallbackEvent("cb_dup", "-1002", 10, None, "sub_ok:1"))
    api.copy_message.assert_not_called()


def test_stale_choose_subject_state_cleared_on_navigation(tmp_path: Path) -> None:
    handler, _, users, _ = _setup_handler(tmp_path)

    handler.handle_update(PrivateMessage("100", 1, "/start", "Ali", "ali", None))
    handler.handle_update(PrivateMessage("100", 2, "Level 1", "Ali", "ali", None))
    handler.handle_update(PrivateMessage("100", 3, "/add_subject", "Ali", "ali", None))
    user = users.get_user("100")
    assert user is not None and user.state == "choose_subject"

    handler.handle_update(
        PrivateMessage("100", 4, messages.MAIN_MENU_BUTTON, "Ali", "ali", None)
    )
    user = users.get_user("100")
    assert user is not None and user.state == "" and user.path == ()


def test_group_reply_delivers_to_user_from_saved_mapping(tmp_path: Path) -> None:
    handler, api, _, _ = _setup_handler(tmp_path)
    api.forward_message.return_value = 800

    # User confirms forwarding message 15 to admin group -> stored as group_msg_id=800
    handler.handle_update(
        CallbackEvent("cb_1", "100", 16, reply_to_message_id=15, data="confirm_send")
    )
    api.reset_mock()

    # Admin replies to group message 800 (even with hidden forward privacy)
    handler.handle_update(
        GroupReplyMessage(
            chat_id="-1002",
            message_id=801,
            reply_to_message_id=800,
            forwarded_user_id="",
            is_bot=False,
        )
    )

    api.copy_message.assert_called_once_with(
        chat_id="100",
        from_chat_id="-1002",
        message_id=801,
        reply_to_message_id=15,
    )
    api.send_message.assert_called_once_with(
        chat_id="-1002",
        text=messages.ADMIN_REPLY_SENT,
        reply_to_message_id=801,
    )


def test_group_reply_falls_back_to_forward_origin_and_handles_failure(
    tmp_path: Path,
) -> None:
    handler, api, _, _ = _setup_handler(tmp_path)

    # Older forwarded message not in DB uses forwarded_user_id fallback
    handler.handle_update(
        GroupReplyMessage(
            chat_id="-1002",
            message_id=810,
            reply_to_message_id=700,
            forwarded_user_id="222",
        )
    )
    api.copy_message.assert_called_once_with(
        chat_id="222",
        from_chat_id="-1002",
        message_id=810,
        reply_to_message_id=None,
    )

    # Delivery failure notifies the group
    api.reset_mock()
    api.copy_message.side_effect = TelegramAPIError("bot was blocked by the user")
    handler.handle_update(
        GroupReplyMessage(
            chat_id="-1002",
            message_id=811,
            reply_to_message_id=700,
            forwarded_user_id="222",
        )
    )
    api.send_message.assert_called_once_with(
        chat_id="-1002",
        text=messages.ADMIN_REPLY_FAILED,
        reply_to_message_id=811,
    )


def test_group_reply_ignores_unrelated_or_bot_or_other_group(tmp_path: Path) -> None:
    handler, api, _, _ = _setup_handler(tmp_path)

    # Admin-to-admin reply (no mapping, no forward origin)
    handler.handle_update(GroupReplyMessage("-1002", 901, 900, ""))
    # Reply from a bot
    handler.handle_update(GroupReplyMessage("-1002", 902, 900, "222", is_bot=True))
    # Reply from a different group
    handler.handle_update(GroupReplyMessage("-9999", 903, 900, "222"))

    api.copy_message.assert_not_called()
    api.send_message.assert_not_called()


def test_broadcast_non_admin_is_ignored(tmp_path: Path) -> None:
    handler, api, users, _ = _setup_handler(tmp_path)
    handler.handle_update(PrivateMessage("100", 1, "/start", "Ali", "ali", None))
    api.reset_mock()

    handler.handle_update(PrivateMessage("100", 2, "/broadcast", "Ali", "ali", None))
    user = users.get_user("100")
    assert user is not None and user.state == ""
    assert api.send_message.call_args.kwargs["text"] == messages.SEND_MSG_TO_ADMIN

    api.reset_mock()
    handler.handle_update(
        CallbackEvent("cb_unauth", "100", 3, reply_to_message_id=2, data="broadcast_send")
    )
    api.copy_message.assert_not_called()


def test_broadcast_admin_confirm_sends_to_all_and_reports_stats(
    tmp_path: Path,
) -> None:
    handler, api, users, _ = _setup_handler(tmp_path)
    users.upsert_user("999", full_name="Admin", username="admin")
    users.upsert_user("100", full_name="Ali", username="ali")
    users.upsert_user("200", full_name="Sara", username="sara")

    handler.handle_update(PrivateMessage("999", 1, "/broadcast", "Admin", "admin", None))
    user = users.get_user("999")
    assert user is not None and user.state == "broadcast"

    api.reset_mock()
    handler.handle_update(
        PrivateMessage("999", 2, "Announcement!", "Admin", "admin", None)
    )
    user = users.get_user("999")
    assert user is not None and user.state == ""
    confirm_call = api.send_message.call_args
    assert "<b>3</b>" in confirm_call.kwargs["text"]
    assert confirm_call.kwargs["html"] is True

    api.reset_mock()
    # User 200 blocks the bot; others succeed
    api.copy_message.side_effect = [10, TelegramAPIError("blocked"), 30]
    with patch("bot.handlers.time.sleep"):
        handler.handle_update(
            CallbackEvent(
                "cb_send", "999", 3, reply_to_message_id=2, data="broadcast_send"
            )
        )

    assert api.copy_message.call_count == 3
    sent_targets = [call.kwargs["chat_id"] for call in api.copy_message.call_args_list]
    assert sent_targets == ["100", "200", "999"]
    summary_text = api.send_message.call_args.kwargs["text"]
    assert "الإجمالي: 3" in summary_text
    assert "تم الإرسال: 2" in summary_text
    assert "فشل الإرسال: 1" in summary_text


def test_broadcast_admin_cancel_sends_nothing(tmp_path: Path) -> None:
    handler, api, users, _ = _setup_handler(tmp_path)
    users.upsert_user("999", full_name="Admin", username="admin")
    users.upsert_user("100", full_name="Ali", username="ali")

    handler.handle_update(
        CallbackEvent(
            "cb_cancel", "999", 3, reply_to_message_id=2, data="broadcast_cancel"
        )
    )
    api.copy_message.assert_not_called()
    api.edit_message_reply_markup.assert_called_once()
    assert api.send_message.call_args.kwargs["text"] == messages.BROADCAST_CANCELLED_MSG


def test_broadcast_double_tap_skips_duplicate_send(tmp_path: Path) -> None:
    handler, api, users, _ = _setup_handler(tmp_path)
    users.upsert_user("999", full_name="Admin", username="admin")
    users.upsert_user("100", full_name="Ali", username="ali")
    api.edit_message_reply_markup.side_effect = TelegramAPIError(
        "Bad Request: message is not modified"
    )

    handler.handle_update(
        CallbackEvent("cb_dup", "999", 3, reply_to_message_id=2, data="broadcast_send")
    )
    api.copy_message.assert_not_called()
    api.answer_callback_query.assert_called_once_with("cb_dup")


def test_reset_all_non_admin_is_ignored(tmp_path: Path) -> None:
    handler, api, users, _ = _setup_handler(tmp_path)
    handler.handle_update(PrivateMessage("100", 1, "/start", "Ali", "ali", None))
    users.update_path("100", ("Level 1",))
    api.reset_mock()

    handler.handle_update(PrivateMessage("100", 2, "/reset_all", "Ali", "ali", None))
    assert api.send_message.call_args.kwargs["text"] == messages.SEND_MSG_TO_ADMIN

    handler.handle_update(
        CallbackEvent("cb_unauth", "100", 3, reply_to_message_id=2, data="reset_all_send")
    )
    user = users.get_user("100")
    assert user is not None and user.path == ("Level 1",)


def test_reset_all_admin_confirm_resets_and_opens_menu_for_all(
    tmp_path: Path,
) -> None:
    handler, api, users, _ = _setup_handler(tmp_path)
    users.upsert_user("999", full_name="Admin", username="admin")
    users.upsert_user("100", full_name="Ali", username="ali")
    users.upsert_user("200", full_name="Sara", username="sara")
    users.update_path("100", ("Level 1",))
    users.update_state("100", "send_history")
    users.update_path("200", ("Level 1",))

    handler.handle_update(PrivateMessage("999", 1, "/reset_all", "Admin", "admin", None))
    confirm_call = api.send_message.call_args
    assert "<b>3</b>" in confirm_call.kwargs["text"]
    assert confirm_call.kwargs["html"] is True

    api.reset_mock()
    # User 200 fails (e.g., blocked the bot); others succeed + admin receives summary
    api.send_message.side_effect = [None, TelegramAPIError("blocked"), None, None]
    with patch("bot.handlers.time.sleep"):
        handler.handle_update(
            CallbackEvent(
                "cb_reset", "999", 2, reply_to_message_id=1, data="reset_all_send"
            )
        )

    u1 = users.get_user("100")
    u2 = users.get_user("200")
    assert u1 is not None and u1.path == () and u1.state == ""
    assert u2 is not None and u2.path == () and u2.state == ""

    menu_targets = [
        call.kwargs["chat_id"]
        for call in api.send_message.call_args_list
        if call.kwargs.get("text") == messages.OPEN_MENU_MSG
    ]
    assert menu_targets == ["100", "200", "999"]
    summary_text = api.send_message.call_args_list[-1].kwargs["text"]
    assert "الإجمالي: 3" in summary_text
    assert "تم الإرسال: 2" in summary_text
    assert "فشل الإرسال: 1" in summary_text


def test_reset_all_admin_cancel_and_double_tap(tmp_path: Path) -> None:
    handler, api, users, _ = _setup_handler(tmp_path)
    users.upsert_user("999", full_name="Admin", username="admin")
    users.upsert_user("100", full_name="Ali", username="ali")
    users.update_path("100", ("Level 1",))

    handler.handle_update(
        CallbackEvent(
            "cb_cancel", "999", 2, reply_to_message_id=1, data="reset_all_cancel"
        )
    )
    user = users.get_user("100")
    assert user is not None and user.path == ("Level 1",)
    assert api.send_message.call_args.kwargs["text"] == messages.RESET_ALL_CANCELLED_MSG

    api.reset_mock()
    api.edit_message_reply_markup.side_effect = TelegramAPIError(
        "Bad Request: message is not modified"
    )
    handler.handle_update(
        CallbackEvent("cb_dup", "999", 2, reply_to_message_id=1, data="reset_all_send")
    )
    api.send_message.assert_not_called()
    user = users.get_user("100")
    assert user is not None and user.path == ("Level 1",)
    api.answer_callback_query.assert_called_once_with("cb_dup")
