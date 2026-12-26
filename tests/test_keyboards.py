import json
from pathlib import Path

from bot.keyboards import KeyboardBuilder
from bot.storage import CurriculumStore, init_db


def _make_builder(tmp_path: Path) -> KeyboardBuilder:
    db_path = tmp_path / "test.db"
    init_db(db_path)
    map_file = tmp_path / "Map.json"
    map_file.write_text(
        json.dumps({"Level 1": {"Physics": "PHYS101", "Math": "MATH101"}}),
        encoding="utf-8",
    )
    curriculum = CurriculumStore(map_file, db_path)
    return KeyboardBuilder(
        curriculum=curriculum,
        nav_buttons=("Main Menu",),
        emojis=(),
    )


def test_build_menu_root_and_nested(tmp_path: Path) -> None:
    builder = _make_builder(tmp_path)

    root_menu = builder.build_menu(())
    assert root_menu["keyboard"] == [[{"text": "Level 1"}]]
    assert root_menu["resize_keyboard"] is True
    assert root_menu["is_persistent"] is True

    nested_menu = builder.build_menu(("Level 1",))
    assert nested_menu["keyboard"] == [
        [{"text": "Physics"}],
        [{"text": "Math"}],
        [{"text": "Main Menu"}],
    ]


def test_build_inline_and_stop_keyboards(tmp_path: Path) -> None:
    builder = _make_builder(tmp_path)

    confirm = builder.build_confirm_inline("Send", "confirm_send")
    assert confirm == {
        "inline_keyboard": [[{"text": "Send", "callback_data": "confirm_send"}]]
    }

    review = builder.build_review_inline("Approve", "ok:1", "Reject", "no:1")
    assert review == {
        "inline_keyboard": [
            [
                {"text": "Approve", "callback_data": "ok:1"},
                {"text": "Reject", "callback_data": "no:1"},
            ]
        ]
    }

    stop = builder.build_stop_keyboard()
    assert stop["keyboard"] == [[{"text": "/stop"}]]
