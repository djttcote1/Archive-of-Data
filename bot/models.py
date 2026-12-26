from dataclasses import dataclass
from typing import TypedDict


class KeyboardButton(TypedDict):
    text: str


class InlineKeyboardButton(TypedDict):
    text: str
    callback_data: str


class ReplyKeyboardMarkup(TypedDict):
    keyboard: list[list[KeyboardButton]]
    resize_keyboard: bool
    is_persistent: bool


class InlineKeyboardMarkup(TypedDict):
    inline_keyboard: list[list[InlineKeyboardButton]]


@dataclass(frozen=True)
class DocumentInfo:
    file_id: str
    file_name: str
    mime_type: str


@dataclass(frozen=True)
class PrivateMessage:
    chat_id: str
    message_id: int
    text: str
    full_name: str
    username: str
    document: DocumentInfo | None


@dataclass(frozen=True)
class GroupReplyMessage:
    chat_id: str
    message_id: int
    reply_to_message_id: int
    forwarded_user_id: str = ""
    is_bot: bool = False


@dataclass(frozen=True)
class CallbackEvent:
    callback_query_id: str
    chat_id: str
    message_id: int
    reply_to_message_id: int | None
    data: str


@dataclass(frozen=True)
class UserRecord:
    chat_id: str
    names: tuple[str, ...]
    usernames: tuple[str, ...]
    path: tuple[str, ...]
    state: str


@dataclass(frozen=True)
class SubmissionRecord:
    id: int
    contributor_id: str
    course_code: str
    subject_name: str
    user_message_id: int
    admin_message_id: int
    status: str


type MapNode = str | dict[str, MapNode]

ReplyMarkup = ReplyKeyboardMarkup | InlineKeyboardMarkup

ParsedUpdate = PrivateMessage | GroupReplyMessage | CallbackEvent
