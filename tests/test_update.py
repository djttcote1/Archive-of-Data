from bot.models import CallbackEvent, GroupReplyMessage, PrivateMessage
from bot.update import _strip_decorative_emojis, parse_update


def test_strip_decorative_emojis_removes_matching_outer_emojis() -> None:
    emojis = ("📚", "🔬")
    assert _strip_decorative_emojis("📚 Physics 🔬", emojis) == "Physics"
    assert _strip_decorative_emojis("Plain text", emojis) == "Plain text"
    assert _strip_decorative_emojis("📚 Only start", emojis) == "📚 Only start"


def test_parse_update_private_message() -> None:
    raw = {
        "update_id": 1,
        "message": {
            "message_id": 42,
            "chat": {"id": 12345, "type": "private"},
            "from": {"first_name": "Ahmed", "last_name": "Gaber", "username": "ahmed"},
            "text": "📚 Level 1 🔬",
        },
    }
    event = parse_update(raw, emojis=("📚", "🔬"))
    assert isinstance(event, PrivateMessage)
    assert event.chat_id == "12345"
    assert event.message_id == 42
    assert event.text == "Level 1"
    assert event.full_name == "Ahmed Gaber"
    assert event.username == "ahmed"
    assert event.document is None


def test_parse_update_ignores_group_message() -> None:
    raw = {
        "update_id": 2,
        "message": {
            "message_id": 10,
            "chat": {"id": -100123, "type": "supergroup"},
            "text": "hello",
        },
    }
    assert parse_update(raw, emojis=()) is None


def test_parse_update_callback_query() -> None:
    raw = {
        "update_id": 3,
        "callback_query": {
            "id": "cb_1",
            "data": "confirm_msg",
            "message": {
                "message_id": 99,
                "chat": {"id": 12345, "type": "private"},
                "reply_to_message": {"message_id": 98},
            },
        },
    }
    event = parse_update(raw, emojis=())
    assert isinstance(event, CallbackEvent)
    assert event.callback_query_id == "cb_1"
    assert event.chat_id == "12345"
    assert event.message_id == 99
    assert event.reply_to_message_id == 98
    assert event.data == "confirm_msg"


def test_parse_update_group_reply_with_forward_origin() -> None:
    raw = {
        "update_id": 4,
        "message": {
            "message_id": 500,
            "chat": {"id": -100123, "type": "supergroup"},
            "from": {"id": 999, "is_bot": False},
            "reply_to_message": {
                "message_id": 499,
                "forward_origin": {
                    "type": "user",
                    "sender_user": {"id": 12345},
                },
            },
            "text": "Here is your answer",
        },
    }
    event = parse_update(raw, emojis=())
    assert isinstance(event, GroupReplyMessage)
    assert event.chat_id == "-100123"
    assert event.message_id == 500
    assert event.reply_to_message_id == 499
    assert event.forwarded_user_id == "12345"
    assert event.is_bot is False


def test_parse_update_group_reply_with_hidden_forward_privacy() -> None:
    raw = {
        "update_id": 5,
        "message": {
            "message_id": 501,
            "chat": {"id": -100123, "type": "supergroup"},
            "from": {"id": 999, "is_bot": False},
            "reply_to_message": {
                "message_id": 498,
                "forward_origin": {"type": "hidden_user", "sender_user_name": "Ali"},
            },
            "text": "Reply text",
        },
    }
    event = parse_update(raw, emojis=())
    assert isinstance(event, GroupReplyMessage)
    assert event.forwarded_user_id == ""
    assert event.reply_to_message_id == 498


def test_parse_update_group_reply_with_legacy_forward_from() -> None:
    raw = {
        "update_id": 6,
        "message": {
            "message_id": 502,
            "chat": {"id": -100123, "type": "group"},
            "from": {"id": 999, "is_bot": True},
            "reply_to_message": {
                "message_id": 497,
                "forward_from": {"id": 54321},
            },
            "text": "Legacy",
        },
    }
    event = parse_update(raw, emojis=())
    assert isinstance(event, GroupReplyMessage)
    assert event.forwarded_user_id == "54321"
    assert event.is_bot is True
