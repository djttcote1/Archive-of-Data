from typing import cast

from bot.models import CallbackEvent, DocumentInfo, ParsedUpdate, PrivateMessage


def _as_str_dict(value: object) -> dict[str, object] | None:
    if not isinstance(value, dict):
        return

    value = cast(dict[object, object], value)

    if not all(isinstance(k, str) for k in value):
        return

    return cast(dict[str, object], value)


def _as_int(value: object) -> int | None:
    # bool is a subclass of int in Python, so exclude it explicitly.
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


def _parse_callback(callback: dict[str, object]) -> CallbackEvent | None:
    callback_query_id = _as_str(callback.get("id"))
    message = _as_str_dict(callback.get("message"))
    if not callback_query_id or message is None:
        return None

    chat = _as_str_dict(message.get("chat"))
    replied_message = _as_str_dict(message.get("reply_to_message"))
    if chat is None or replied_message is None:
        return None

    chat_id = _as_int(chat.get("id"))
    replied_message_id = _as_int(replied_message.get("message_id"))
    if chat_id is None or replied_message_id is None:
        return None

    return CallbackEvent(
        callback_query_id=callback_query_id,
        chat_id=str(chat_id),
        message_id=replied_message_id,
        data=_as_str(callback.get("data")),
    )


def parse_update(
    raw_update: dict[str, object],
    emojis: tuple[str, ...] = (),
) -> ParsedUpdate | None:
    """Parse a raw Telegram update into a strongly typed event, or None if unsupported."""
    message = _as_str_dict(raw_update.get("message"))
    if message is not None:
        return _parse_private_message(message, emojis)

    callback = _as_str_dict(raw_update.get("callback_query"))
    if callback is not None:
        return _parse_callback(callback)

    return None
