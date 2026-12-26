import io
import logging
from collections.abc import Mapping, Sequence
from typing import cast

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from bot.models import InlineKeyboardMarkup, ReplyMarkup

logger = logging.getLogger(__name__)

type JsonValue = (
    None | bool | int | float | str | Sequence[JsonValue] | Mapping[str, JsonValue]
)


class TelegramAPIError(RuntimeError):
    """Raised when the Telegram Bot API returns an error or the request fails."""


class TelegramAPI:
    def __init__(self, bot_token: str, timeout: float = 10.0) -> None:
        self._base_url = f"https://api.telegram.org/bot{bot_token}"
        self._file_base_url = f"https://api.telegram.org/file/bot{bot_token}"
        self._timeout = timeout
        self._session = requests.Session()

        retry_strategy = Retry(
            total=3,
            backoff_factor=0.5,
            status_forcelist=[500, 502, 503, 504],
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)

    def _post(self, method: str, payload: Mapping[str, JsonValue]) -> dict[str, object]:
        url = f"{self._base_url}/{method}"
        try:
            response = self._session.post(url, json=payload, timeout=self._timeout)
            response.raise_for_status()
            raw_body: object = response.json()
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "unknown"
            detail = "unknown"
            if exc.response is not None:
                try:
                    err_body = exc.response.json()
                    if isinstance(err_body, dict) and isinstance(
                        err_body.get("description"), str
                    ):
                        detail = err_body["description"]
                    else:
                        detail = exc.response.text
                except ValueError:
                    detail = exc.response.text
            raise TelegramAPIError(
                f"Telegram HTTP error in '{method}' (status={status}) desc: {detail}"
            ) from None
        except (requests.RequestException, ValueError) as exc:
            raise TelegramAPIError(
                f"Telegram request '{method}' failed ({type(exc).__name__})"
            ) from None

        if not isinstance(raw_body, dict):
            raise TelegramAPIError(f"Unexpected response format in '{method}'")

        raw_dict = cast(dict[object, object], raw_body)
        if not all(isinstance(k, str) for k in raw_dict):
            raise TelegramAPIError(f"Unexpected response format in '{method}'")

        body = cast(dict[str, object], raw_dict)
        if body.get("ok") is not True or not response.ok:
            description = body.get("description")
            detail = (
                description
                if isinstance(description, str)
                else f"HTTP {response.status_code}"
            )
            raise TelegramAPIError(f"Telegram API error in '{method}': {detail}")

        return body

    def set_webhook(
        self,
        url: str,
        secret_token: str = "",
        allowed_updates: list[str] | None = None,
    ) -> None:
        payload: dict[str, JsonValue] = {
            "url": url,
            "allowed_updates": allowed_updates or ["message", "callback_query"],
        }
        if secret_token:
            payload["secret_token"] = secret_token
        self._post("setWebhook", payload)

    def send_message(
        self,
        chat_id: str,
        text: str,
        reply_markup: ReplyMarkup | None = None,
        reply_to_message_id: int | None = None,
        html: bool = False,
    ) -> None:
        payload: dict[str, JsonValue] = {"chat_id": chat_id, "text": text}
        if reply_to_message_id is not None:
            payload["reply_parameters"] = {"message_id": reply_to_message_id}
        if reply_markup is not None:
            payload["reply_markup"] = cast(JsonValue, reply_markup)
        if html:
            payload["parse_mode"] = "HTML"
        self._post("sendMessage", payload)

    @staticmethod
    def _extract_message_id(body: dict[str, object], method: str) -> int:
        result = body.get("result")
        if not isinstance(result, dict):
            raise TelegramAPIError(f"Invalid '{method}' response: missing 'result'")

        result_dict = cast(dict[object, object], result)
        new_id = result_dict.get("message_id")
        if isinstance(new_id, bool) or not isinstance(new_id, int):
            raise TelegramAPIError(f"Invalid '{method}' response: missing 'message_id'")

        return new_id

    def copy_message(
        self,
        chat_id: str,
        from_chat_id: str,
        message_id: int,
        reply_to_message_id: int | None = None,
    ) -> int:
        payload: dict[str, JsonValue] = {
            "chat_id": chat_id,
            "from_chat_id": from_chat_id,
            "message_id": message_id,
        }
        if reply_to_message_id is not None:
            payload["reply_parameters"] = {
                "message_id": reply_to_message_id,
                "allow_sending_without_reply": True,
            }
        body = self._post("copyMessage", payload)
        return self._extract_message_id(body, "copyMessage")

    def copy_messages(
        self,
        chat_id: str,
        from_chat_id: str,
        message_ids: list[int],
    ) -> None:
        payload: dict[str, JsonValue] = {
            "chat_id": chat_id,
            "from_chat_id": from_chat_id,
            "message_ids": sorted(message_ids),
        }
        self._post("copyMessages", payload)

    def forward_message(
        self,
        chat_id: str,
        from_chat_id: str,
        message_id: int,
    ) -> int:
        payload: dict[str, JsonValue] = {
            "chat_id": chat_id,
            "from_chat_id": from_chat_id,
            "message_id": message_id,
        }
        body = self._post("forwardMessage", payload)
        return self._extract_message_id(body, "forwardMessage")

    def answer_callback_query(self, callback_query_id: str) -> None:
        payload: dict[str, JsonValue] = {"callback_query_id": callback_query_id}
        self._post("answerCallbackQuery", payload)

    def edit_message_reply_markup(
        self,
        chat_id: str,
        message_id: int,
        reply_markup: InlineKeyboardMarkup | None = None,
    ) -> None:
        """Edit or remove (if reply_markup is None) an inline keyboard from a message."""
        payload: dict[str, JsonValue] = {
            "chat_id": chat_id,
            "message_id": message_id,
        }
        if reply_markup is not None:
            payload["reply_markup"] = cast(JsonValue, reply_markup)
        self._post("editMessageReplyMarkup", payload)

    def download_file(self, file_id: str) -> io.BytesIO | None:
        try:
            body = self._post("getFile", {"file_id": file_id})
            result = body.get("result")
            if not isinstance(result, dict):
                raise TelegramAPIError("Invalid 'getFile' response: missing 'result'")

            result_dict = cast(dict[object, object], result)
            file_path = result_dict.get("file_path")
            if not isinstance(file_path, str) or not file_path:
                raise TelegramAPIError(
                    "Invalid 'getFile' response: missing 'file_path'"
                )

            download_url = f"{self._file_base_url}/{file_path}"
            file_response = self._session.get(download_url, timeout=(5.0, 30.0))
            file_response.raise_for_status()
            return io.BytesIO(file_response.content)
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "unknown"
            logger.warning("Failed to download file_id=%s (status=%s)", file_id, status)
            return None
        except (TelegramAPIError, requests.RequestException) as exc:
            logger.warning(
                "Failed to download file_id=%s (%s)", file_id, type(exc).__name__
            )
            return None
