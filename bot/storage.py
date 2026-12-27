import json
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import cast

from bot.models import MapNode, SubmissionRecord, UserRecord


@contextmanager
def _transaction(db_path: Path) -> Generator[sqlite3.Connection]:
    with closing(sqlite3.connect(db_path, timeout=10.0)) as conn:
        conn.execute("PRAGMA busy_timeout = 5000")
        with conn:
            yield conn


def _decode_str_tuple(raw: str) -> tuple[str, ...]:
    parsed: object = json.loads(raw)
    if not isinstance(parsed, list):
        raise TypeError("Expected JSON array of strings")
    items = cast(list[object], parsed)
    if not all(isinstance(item, str) for item in items):
        raise ValueError("Expected JSON array of strings")
    return tuple(cast(list[str], items))


def _encode_str_tuple(values: tuple[str, ...]) -> str:
    return json.dumps(list(values), ensure_ascii=False)


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path, timeout=10.0)) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 5000")
        with conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    chat_id TEXT PRIMARY KEY, 
                    names TEXT NOT NULL DEFAULT '[]', 
                    usernames TEXT NOT NULL DEFAULT '[]', 
                    path TEXT NOT NULL DEFAULT '[]',
                    state TEXT NOT NULL DEFAULT ''
                )
                """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS course_materials (
                    course_code TEXT NOT NULL,
                    message_id INTEGER NOT NULL,
                    PRIMARY KEY (course_code, message_id)
                )
                """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS submissions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    contributor_id TEXT NOT NULL,
                    course_code TEXT NOT NULL,
                    subject_name TEXT NOT NULL DEFAULT '',
                    user_message_id INTEGER NOT NULL DEFAULT 0,
                    admin_message_id INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending'
                )
                """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS raw_updates (
                    update_id INTEGER PRIMARY KEY,
                    raw_payload TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS forwarded_messages (
                    group_message_id INTEGER PRIMARY KEY,
                    user_chat_id TEXT NOT NULL,
                    user_message_id INTEGER NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """)


class UserStore:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    @contextmanager
    def _transaction(self) -> Generator[sqlite3.Connection]:
        with _transaction(self._db_path) as conn:
            yield conn

    @staticmethod
    def _row_to_user(row: tuple[object, ...]) -> UserRecord:
        chat_id, raw_names, raw_usernames, raw_path, state = row
        if not (
            isinstance(chat_id, str)
            and isinstance(raw_names, str)
            and isinstance(raw_usernames, str)
            and isinstance(raw_path, str)
            and isinstance(state, str)
        ):
            raise TypeError("Corrupted user row in SQLite database")

        return UserRecord(
            chat_id=chat_id,
            names=_decode_str_tuple(raw_names),
            usernames=_decode_str_tuple(raw_usernames),
            path=_decode_str_tuple(raw_path),
            state=state,
        )

    def get_user(self, chat_id: str) -> UserRecord | None:
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT chat_id, names, usernames, path, state FROM users WHERE chat_id = ?",
                (chat_id,),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_user(row)

    def upsert_user(
        self,
        chat_id: str,
        full_name: str,
        username: str,
    ) -> tuple[UserRecord, bool]:
        """Insert a new user or update names/usernames. Returns (user, is_first_time)."""
        with self._transaction() as conn:
            initial_names = (full_name,) if full_name else ()
            initial_usernames = (username,) if username else ()
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO users (chat_id, names, usernames, path, state)
                VALUES (?, ?, ?, '[]', '')
                """,
                (
                    chat_id,
                    _encode_str_tuple(initial_names),
                    _encode_str_tuple(initial_usernames),
                ),
            )
            is_first_time = cursor.rowcount == 1

            row = conn.execute(
                "SELECT chat_id, names, usernames, path, state FROM users WHERE chat_id = ?",
                (chat_id,),
            ).fetchone()
            if row is None:
                raise RuntimeError(f"Failed to load user after upsert: {chat_id}")

            user = self._row_to_user(row)
            if is_first_time:
                return user, True

            new_names = (
                (*user.names, full_name)
                if full_name and full_name not in user.names
                else user.names
            )
            new_usernames = (
                (*user.usernames, username)
                if username and username not in user.usernames
                else user.usernames
            )

            if new_names != user.names or new_usernames != user.usernames:
                conn.execute(
                    "UPDATE users SET names = ?, usernames = ? WHERE chat_id = ?",
                    (
                        _encode_str_tuple(new_names),
                        _encode_str_tuple(new_usernames),
                        chat_id,
                    ),
                )
                user = UserRecord(
                    chat_id=user.chat_id,
                    names=new_names,
                    usernames=new_usernames,
                    path=user.path,
                    state=user.state,
                )

            return user, False

    def update_path(self, chat_id: str, path: tuple[str, ...]) -> None:
        with self._transaction() as conn:
            conn.execute(
                "UPDATE users SET path = ? WHERE chat_id = ?",
                (_encode_str_tuple(path), chat_id),
            )

    def update_state(self, chat_id: str, state: str) -> None:
        with self._transaction() as conn:
            conn.execute(
                "UPDATE users SET state = ? WHERE chat_id = ?",
                (state, chat_id),
            )

    def reset_user(self, chat_id: str) -> None:
        """Reset navigation path and state atomically (used on /start)."""
        with self._transaction() as conn:
            conn.execute(
                "UPDATE users SET path = '[]', state = '' WHERE chat_id = ?",
                (chat_id,),
            )

    def get_all_chat_ids(self) -> tuple[str, ...]:
        """Return all registered user chat IDs ordered deterministically."""
        with self._transaction() as conn:
            rows = conn.execute("SELECT chat_id FROM users ORDER BY chat_id").fetchall()
        return tuple(str(row[0]) for row in rows)

    def reset_all_users(self) -> int:
        """Reset navigation path and state for all users. Returns affected row count."""
        with self._transaction() as conn:
            cursor = conn.execute("UPDATE users SET path = '[]', state = ''")
            return cursor.rowcount


def _validate_map_node(node: object) -> MapNode:
    if isinstance(node, str):
        return node
    if not isinstance(node, dict):
        raise TypeError("Invalid Map.json structure")

    node = cast(dict[object, object], node)

    if all(isinstance(k, str) for k in node):
        validated: dict[str, MapNode] = {}
        for key, value in node.items():
            validated[cast(str, key)] = _validate_map_node(value)
        return validated
    raise ValueError("Invalid Map.json structure")


def _load_map(map_path: Path) -> dict[str, MapNode]:
    raw: object = json.loads(map_path.read_text(encoding="utf-8"))
    validated = _validate_map_node(raw)
    if not isinstance(validated, dict):
        raise TypeError("Map.json root must be a JSON object")
    return validated


class CurriculumStore:
    def __init__(self, map_path: Path, db_path: Path) -> None:
        self._map = _load_map(map_path)
        self._db_path = db_path
        self._all_buttons = self._collect_all_buttons(self._map)

    @contextmanager
    def _transaction(self) -> Generator[sqlite3.Connection]:
        with _transaction(self._db_path) as conn:
            yield conn

    @staticmethod
    def _collect_all_buttons(root: dict[str, MapNode]) -> frozenset[str]:
        buttons: set[str] = set()

        def walk(node: MapNode) -> None:
            if isinstance(node, dict):
                for key, value in node.items():
                    buttons.add(key)
                    walk(value)

        walk(root)
        return frozenset(buttons)

    def remove_course_message(self, course_code: str, message_id: int) -> None:
        with self._transaction() as conn:
            conn.execute(
                "DELETE FROM course_materials WHERE course_code = ? AND message_id = ?",
                (course_code, message_id),
            )

    def get_node(self, path: tuple[str, ...]) -> MapNode | None:
        pointer: MapNode = self._map
        for step in path:
            if isinstance(pointer, dict) and step in pointer:
                pointer = pointer[step]
            else:
                return None
        return pointer

    def get_message_ids(self, course_code: str) -> tuple[int, ...]:
        """Fetch all message IDs for a course strictly sorted ascending."""
        with self._transaction() as conn:
            rows = conn.execute(
                "SELECT message_id FROM course_materials WHERE course_code = ? ORDER BY message_id ASC",
                (course_code,),
            ).fetchall()
        return tuple(row[0] for row in rows)

    def add_course_message(self, course_code: str, message_id: int) -> None:
        """Add a newly approved message_id to a course."""
        with self._transaction() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO course_materials (course_code, message_id) VALUES (?, ?)",
                (course_code, message_id),
            )

    @property
    def all_buttons(self) -> frozenset[str]:
        return self._all_buttons


class SubmissionStore:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    @contextmanager
    def _transaction(self) -> Generator[sqlite3.Connection]:
        with _transaction(self._db_path) as conn:
            yield conn

    def create_submission(
        self,
        contributor_id: str,
        course_code: str,
        subject_name: str,
        user_message_id: int,
        admin_message_id: int,
    ) -> int:
        with self._transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO submissions (
                    contributor_id, course_code, subject_name,
                    user_message_id, admin_message_id, status
                )
                VALUES (?, ?, ?, ?, ?, 'pending')
                """,
                (
                    contributor_id,
                    course_code,
                    subject_name,
                    user_message_id,
                    admin_message_id,
                ),
            )
            return cursor.lastrowid or 0

    def claim_pending_submission(
        self, submission_id: int, new_status: str
    ) -> SubmissionRecord | None:
        """Atomically transition a pending submission to new_status and return it."""
        with self._transaction() as conn:
            cursor = conn.execute(
                "UPDATE submissions SET status = ? WHERE id = ? AND status = 'pending'",
                (new_status, submission_id),
            )
            if cursor.rowcount != 1:
                return None
            row = conn.execute(
                """
                SELECT id, contributor_id, course_code, subject_name, user_message_id, admin_message_id, status
                FROM submissions WHERE id = ?
                """,
                (submission_id,),
            ).fetchone()
        if row is None:
            return None
        return SubmissionRecord(
            id=row[0],
            contributor_id=row[1],
            course_code=row[2],
            subject_name=row[3],
            user_message_id=row[4],
            admin_message_id=row[5],
            status=row[6],
        )

    def update_status(self, submission_id: int, status: str) -> None:
        with self._transaction() as conn:
            conn.execute(
                "UPDATE submissions SET status = ? WHERE id = ?",
                (status, submission_id),
            )


class ForwardedMessageStore:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def save(
        self, group_message_id: int, user_chat_id: str, user_message_id: int
    ) -> None:
        with _transaction(self._db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO forwarded_messages (
                    group_message_id, user_chat_id, user_message_id
                )
                VALUES (?, ?, ?)
                """,
                (group_message_id, user_chat_id, user_message_id),
            )

    def get(self, group_message_id: int) -> tuple[str, int] | None:
        with _transaction(self._db_path) as conn:
            row = conn.execute(
                """
                SELECT user_chat_id, user_message_id
                FROM forwarded_messages
                WHERE group_message_id = ?
                """,
                (group_message_id,),
            ).fetchone()
        if row is None:
            return None
        return str(row[0]), int(row[1])


def save_raw_update(
    db_path: Path, update_id: int, raw_payload: dict[str, object]
) -> bool:
    """Persist a raw Telegram update atomically. Returns True if newly inserted."""
    with _transaction(db_path) as conn:
        cursor = conn.execute(
            "INSERT OR IGNORE INTO raw_updates (update_id, raw_payload) VALUES (?, ?)",
            (update_id, json.dumps(raw_payload, ensure_ascii=False)),
        )
        return cursor.rowcount == 1
