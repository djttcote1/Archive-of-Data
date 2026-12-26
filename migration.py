import json
import sqlite3
import sys
from pathlib import Path
from typing import cast

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "Data" / "Data.json"
DB_FILE = BASE_DIR / "Data" / "bot.db"


def migrate() -> None:
    if not DATA_FILE.exists():
        print(f"Error: {DATA_FILE} not found.", file=sys.stderr)
        return

    raw_data: object = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    if not isinstance(raw_data, dict):
        print("Error: Invalid Data.json format.", file=sys.stderr)
        return

    raw_data = cast(dict[object, object], raw_data)

    DB_FILE.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(DB_FILE) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS course_materials (
                course_code TEXT NOT NULL,
                message_id INTEGER NOT NULL,
                PRIMARY KEY (course_code, message_id)
            )
            """)

        total_inserted = 0
        for course_code, val in raw_data.items():
            if not isinstance(course_code, str):
                continue

            ids: list[int] = []
            if isinstance(val, list):
                val = cast(list[object], val)
                ids = [i for i in val if isinstance(i, int) and not isinstance(i, bool)]
            elif isinstance(val, dict):

                val = cast(dict[object, object], val)
                for sub_list in val.values():
                    if isinstance(sub_list, list):
                        sub_list = cast(list[object], sub_list)
                        ids.extend(
                            i
                            for i in sub_list
                            if isinstance(i, int) and not isinstance(i, bool)
                        )

            for msg_id in ids:
                cursor = conn.execute(
                    "INSERT OR IGNORE INTO course_materials (course_code, message_id) VALUES (?, ?)",
                    (course_code, msg_id),
                )
                total_inserted += cursor.rowcount

    print(
        f"Done! Migrated {total_inserted} materials across {len(raw_data)} courses into {DB_FILE.name}."
    )


if __name__ == "__main__":
    migrate()
