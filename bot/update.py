from typing import cast

from bot.models import (
    CallbackEvent,
    DocumentInfo,
    GroupReplyMessage,
    ParsedUpdate,
    PrivateMessage,
)


def _as_str_dict(value: object) -> dict[str, object] | None:
    if not isinstance(value, dict):
        return

    value = cast(dict[object, object], value)

    if not all(isinstance(k, str) for k in value):
        return

    return cast(dict[str, object], value)


def _as_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _as_str(value: object) -> str:
    return value if isinstance(value, str) else ""


def _strip_decorative_emojis(text: str, emojis: tuple[str, ...]) -> str:
    if not text or not emojis:
        return text

    start_emoji = next((e for e in emojis if text.startswith(e)), None)
    if start_emoji is None:
        return text

    after_start = text[len(start_emoji) :]
    end_emoji = next((e for e in emojis if after_start.endswith(e)), None)
    if end_emoji is None:
        return text

    inner = after_start[: -len(end_emoji)].strip()
    return inner if inner else text


def _extract_document(message: dict[str, object]) -> DocumentInfo | None:
    doc = _as_str_dict(message.get("document"))
    if doc is None:
        return None

    file_id = _as_str(doc.get("file_id"))
    if not file_id:
        return None

    return DocumentInfo(
        file_id=file_id,
        file_name=_as_str(doc.get("file_name")),
        mime_type=_as_str(doc.get("mime_type")),
    )


def _parse_private_message(
    message: dict[str, object],
    emojis: tuple[str, ...],
) -> PrivateMessage | None:
    chat = _as_str_dict(message.get("chat"))
    if chat is None or chat.get("type") != "private":
        return None

    chat_id = _as_int(chat.get("id"))
    message_id = _as_int(message.get("message_id"))
    if chat_id is None or message_id is None:
        return None

    sender = _as_str_dict(message.get("from")) or chat
    first_name = _as_str(sender.get("first_name")).strip()
    last_name = _as_str(sender.get("last_name")).strip()
    full_name = " ".join(part for part in (first_name, last_name) if part)

    raw_text = _as_str(message.get("text"))
    clean_text = _strip_decorative_emojis(raw_text, emojis)

    return PrivateMessage(
        chat_id=str(chat_id),
        message_id=message_id,
        text=clean_text,
        full_name=full_name,
        username=_as_str(sender.get("username")),
        document=_extract_document(message),
    )


def _extract_forwarded_user_id(reply_to: dict[str, object]) -> str:
    origin = _as_str_dict(reply_to.get("forward_origin"))
    if origin is not None and origin.get("type") == "user":
        sender = _as_str_dict(origin.get("sender_user"))
        sender_id = _as_int(sender.get("id")) if sender is not None else None
        if sender_id is not None:
            return str(sender_id)

    legacy_forward = _as_str_dict(reply_to.get("forward_from"))
    legacy_id = (
        _as_int(legacy_forward.get("id")) if legacy_forward is not None else None
    )
    return str(legacy_id) if legacy_id is not None else ""


def _parse_group_reply_message(message: dict[str, object]) -> GroupReplyMessage | None:
    chat = _as_str_dict(message.get("chat"))
    if chat is None or chat.get("type") not in ("group", "supergroup"):
        return None

    reply_to = _as_str_dict(message.get("reply_to_message"))
    if reply_to is None:
        return None

    chat_id = _as_int(chat.get("id"))
    message_id = _as_int(message.get("message_id"))
    reply_to_message_id = _as_int(reply_to.get("message_id"))
    if chat_id is None or message_id is None or reply_to_message_id is None:
        return None

    sender = _as_str_dict(message.get("from"))
    is_bot = bool(sender.get("is_bot")) if sender is not None else False

    return GroupReplyMessage(
        chat_id=str(chat_id),
        message_id=message_id,
        reply_to_message_id=reply_to_message_id,
        forwarded_user_id=_extract_forwarded_user_id(reply_to),
        is_bot=is_bot,
    )


def _parse_message(
    message: dict[str, object],
    emojis: tuple[str, ...],
) -> PrivateMessage | GroupReplyMessage | None:
    chat = _as_str_dict(message.get("chat"))
    if chat is None:
        return None

    chat_type = chat.get("type")
    if chat_type == "private":
        return _parse_private_message(message, emojis)
    if chat_type in ("group", "supergroup"):
        return _parse_group_reply_message(message)
    return None


def _parse_callback(callback: dict[str, object]) -> CallbackEvent | None:
    callback_query_id = _as_str(callback.get("id"))
    message = _as_str_dict(callback.get("message"))
    if not callback_query_id or message is None:
        return None

    chat = _as_str_dict(message.get("chat"))
    if chat is None:
        return None

    chat_id = _as_int(chat.get("id"))
    message_id = _as_int(message.get("message_id"))
    if chat_id is None or message_id is None:
        return None

    reply_to = _as_str_dict(message.get("reply_to_message"))
    reply_to_message_id = _as_int(reply_to.get("message_id")) if reply_to else None

    return CallbackEvent(
        callback_query_id=callback_query_id,
        chat_id=str(chat_id),
        message_id=message_id,
        reply_to_message_id=reply_to_message_id,
        data=_as_str(callback.get("data")),
    )


def parse_update(
    raw_update: dict[str, object],
    emojis: tuple[str, ...] = (),
) -> ParsedUpdate | None:
    """Parse a raw Telegram update into a strongly typed event, or None if unsupported."""
    message = _as_str_dict(raw_update.get("message"))
    if message is not None:
        return _parse_message(message, emojis)

    callback = _as_str_dict(raw_update.get("callback_query"))
    if callback is not None:
        return _parse_callback(callback)

    return None
