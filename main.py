import hmac
import logging
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import cast

from flask import Flask, request

import messages
from bot.api import TelegramAPI
from bot.handlers import BotHandler
from bot.keyboards import KeyboardBuilder
from bot.storage import (
    CurriculumStore,
    ForwardedMessageStore,
    SubmissionStore,
    UserStore,
    init_db,
    save_raw_update,
)
from bot.update import parse_update
from settings import Settings, load_settings
from transcript.workflow import process_transcript

TELEGRAM_MAX_MESSAGE_LENGTH = 4000
MAX_WEBHOOK_PAYLOAD_BYTES = 1 * 1024 * 1024

LOGS_DIR = Path(__file__).resolve().parent / "logs"
LOGS_DIR.mkdir(exist_ok=True)
LOG_FILE = LOGS_DIR / "bot.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        RotatingFileHandler(
            LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        ),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger(__name__)


def _is_valid_webhook_secret(received_secret: str | None, expected_secret: str) -> bool:
    if not expected_secret or not received_secret:
        return False
    return hmac.compare_digest(received_secret, expected_secret)


def _extract_update(raw_json: object) -> tuple[int, dict[str, object]] | None:
    if not isinstance(raw_json, dict):
        return
    raw_json = cast(dict[object, object], raw_json)
    if not all(isinstance(k, str) for k in raw_json):
        return None
    raw_update = cast(dict[str, object], raw_json)
    update_id = raw_update.get("update_id")
    if isinstance(update_id, bool) or not isinstance(update_id, int):
        return None
    return update_id, raw_update


def _format_error_for_admin(exc: Exception, update_id: int) -> str:
    tb = traceback.format_exc()
    text = (
        f"Unhandled Error (update_id={update_id}):\n{type(exc).__name__}: {exc}\n\n{tb}"
    )
    if len(text) > TELEGRAM_MAX_MESSAGE_LENGTH:
        text = text[:TELEGRAM_MAX_MESSAGE_LENGTH] + "\n...[truncated]"
    return text


def create_app(settings: Settings | None = None) -> Flask:
    cfg = settings if settings is not None else load_settings()

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_WEBHOOK_PAYLOAD_BYTES
    init_db(cfg.db_file)

    users = UserStore(cfg.db_file)
    curriculum = CurriculumStore(cfg.map_file, cfg.db_file)
    submissions = SubmissionStore(cfg.db_file)
    forwarded_messages = ForwardedMessageStore(cfg.db_file)
    keyboards = KeyboardBuilder(
        curriculum=curriculum,
        nav_buttons=(messages.MAIN_MENU_BUTTON,),
        emojis=messages.EMOJIS,
    )
    api = TelegramAPI(bot_token=cfg.bot_token)
    handler = BotHandler(
        settings=cfg,
        api=api,
        users=users,
        curriculum=curriculum,
        submissions=submissions,
        keyboards=keyboards,
        process_transcript=process_transcript,
        forwarded_messages=forwarded_messages,
    )

    def _process_update(raw_update: dict[str, object]) -> None:
        event = parse_update(raw_update, emojis=messages.EMOJIS)
        if event is not None:
            handler.handle_update(event)

    @app.get("/health")
    def health_check() -> tuple[str, int]:
        return "ok", 200

    @app.post("/webhook")
    def handle_telegram_update() -> tuple[str, int]:
        received_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
        if not _is_valid_webhook_secret(received_secret, cfg.webhook_secret):
            logger.warning("Rejected webhook request with invalid secret token.")
            return "forbidden", 403

        extracted = _extract_update(request.get_json(silent=True))
        if extracted is None:
            logger.warning("Rejected malformed webhook payload.")
            return "bad request", 400

        update_id, raw_update = extracted
        is_new_update = save_raw_update(cfg.db_file, update_id, raw_update)
        if not is_new_update:
            logger.info("Skipping duplicate webhook update_id=%s", update_id)
            return "ok", 200

        try:
            _process_update(raw_update)
        except Exception as exc:
            logger.exception("Unhandled error while processing update_id=%s", update_id)
            try:
                api.send_message(
                    chat_id=cfg.admin_id,
                    text=_format_error_for_admin(exc, update_id),
                )
            except Exception:
                logger.exception("Failed to notify admin about update_id=%s", update_id)

        return "ok", 200

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
