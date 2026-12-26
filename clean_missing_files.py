import sqlite3
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from bot.api import TelegramAPI, TelegramAPIError
from settings import load_settings

CHECK_DELAY_SECONDS = 3.2


def clean_dead_messages() -> None:
    cfg = load_settings()
    api = TelegramAPI(bot_token=cfg.bot_token)
    db_path = cfg.db_file

    def is_message_alive(chat_id: str, message_id: int) -> bool:
        try:
            api.edit_message_reply_markup(
                chat_id=chat_id, message_id=message_id, reply_markup=None
            )
            return True
        except TelegramAPIError as exc:
            err_text = str(exc).lower()
            print(err_text)
            return "message to edit not found" not in err_text

    if not db_path.exists():
        print(f"Error: Database not found at {db_path}", file=sys.stderr)
        return

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT course_code, message_id FROM course_materials ORDER BY course_code, message_id ASC"
        ).fetchall()

    if not rows:
        print("No materials found in database.")
        return

    print(f"Found {len(rows)} registered message IDs. Starting silent scan...")
    print(
        f"Safe delay: {CHECK_DELAY_SECONDS}s per message to avoid Telegram 429 limits.\n"
    )

    purged_count = 0

    with sqlite3.connect(db_path) as conn:
        for index, (course_code, msg_id) in enumerate(rows, start=1):
            while True:
                try:
                    alive = is_message_alive(cfg.source_channel_id, msg_id)
                    if not alive:
                        conn.execute(
                            "DELETE FROM course_materials WHERE course_code = ? AND message_id = ?",
                            (course_code, msg_id),
                        )
                        conn.commit()
                        purged_count += 1
                        print(
                            f"[{index}/{len(rows)}] ❌ DELETED & PURGED: course={course_code}, msg_id={msg_id}"
                        )
                    else:
                        print(
                            f"[{index}/{len(rows)}] ✅ ALIVE: course={course_code}, msg_id={msg_id}"
                        )

                    time.sleep(CHECK_DELAY_SECONDS)
                    break
                except (TelegramAPIError, sqlite3.Error) as exc:
                    print(exc)
                    time.sleep(5)

    print(f"\n🎉 Cleanup finished! Purged {purged_count} dead messages.")


if __name__ == "__main__":
    clean_dead_messages()
