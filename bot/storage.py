import json
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import cast

from bot.models import MapNode, UserRecord


def _decode_str_tuple(raw: str) -> tuple[str, ...]:
    parsed: object = json.loads(raw)
    if not isinstance(parsed, list):
        raise ValueError("Expected JSON array of strings")
    items = cast(list[object], parsed)
    if not all(isinstance(item, str) for item in items):
        raise ValueError("Expected JSON array of strings")
    return tuple(cast(list[str], items))


def _encode_str_tuple(values: tuple[str, ...]) -> str:
    return json.dumps(list(values), ensure_ascii=False)


class UserStore:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._init_db()

    @contextmanager
    def _transaction(self) -> Generator[sqlite3.Connection]:
        with closing(sqlite3.connect(self._db_path, timeout=10.0)) as conn:
            conn.execute("PRAGMA busy_timeout = 5000")
            with conn:
                yield conn

    def _init_db(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._transaction() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    chat_id TEXT PRIMARY KEY,
                    names TEXT NOT NULL DEFAULT '[]',
                    usernames TEXT NOT NULL DEFAULT '[]',
                    path TEXT NOT NULL DEFAULT '[]',
                    state TEXT NOT NULL DEFAULT ''
                )
                """)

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
            raise ValueError("Corrupted user row in SQLite database")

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


def _validate_map_node(node: object) -> MapNode:
    if isinstance(node, str):
        return node
    if not isinstance(node, dict):
        raise ValueError("Invalid Map.json structure")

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
        raise ValueError("Map.json root must be a JSON object")
    return validated


def _load_data(data_path: Path) -> dict[str, tuple[int, ...]]:
    raw: object = json.loads(data_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Data.json root must be a JSON object")

    raw = cast(dict[object, object], raw)

    result: dict[str, tuple[int, ...]] = {}
    for code, raw_ids in raw.items():
        if not isinstance(code, str) or not isinstance(raw_ids, list):
            raise ValueError(f"Invalid entry in Data.json for key: {code!r}")
        raw_ids = cast(list[object], raw_ids)
        if not all(isinstance(i, int) and not isinstance(i, bool) for i in raw_ids):
            raise ValueError(f"Message IDs must be integers for course: {code}")
        result[code] = tuple(cast(list[int], raw_ids))

    return result


class CurriculumStore:
    def __init__(self, map_path: Path, data_path: Path) -> None:
        self._map = _load_map(map_path)
        self._data = _load_data(data_path)
        self._all_buttons = self._collect_all_buttons(self._map)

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

    def get_node(self, path: tuple[str, ...]) -> MapNode | None:
        pointer: MapNode = self._map
        for step in path:
            if isinstance(pointer, dict) and step in pointer:
                pointer = pointer[step]
            else:
                return None
        return pointer

    def get_message_ids(self, course_code: str) -> tuple[int, ...]:
        return self._data.get(course_code, ())

    @property
    def all_buttons(self) -> frozenset[str]:
        return self._all_buttons
