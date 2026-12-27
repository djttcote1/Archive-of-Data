import json
from pathlib import Path

from bot.storage import (
    CurriculumStore,
    ForwardedMessageStore,
    SubmissionStore,
    UserStore,
    init_db,
    save_raw_update,
)


def test_user_store_create_and_update(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)
    store = UserStore(db_path)

    assert store.get_user("100") is None

    user, is_new = store.upsert_user("100", full_name="Sara Ali", username="sara")
    assert is_new is True
    assert user.chat_id == "100"
    assert user.names == ("Sara Ali",)
    assert user.usernames == ("sara",)
    assert user.path == ()
    assert user.state == ""

    store.update_path("100", ("Level 1", "Math"))
    store.update_state("100", "awaiting_pdf")

    updated = store.get_user("100")
    assert updated is not None
    assert updated.path == ("Level 1", "Math")
    assert updated.state == "awaiting_pdf"


def test_curriculum_store_navigation(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)

    map_file = tmp_path / "Map.json"
    map_file.write_text(
        json.dumps({"Level 1": {"Physics": "PHYS101"}}),
        encoding="utf-8",
    )

    curriculum = CurriculumStore(map_file, db_path)
    assert curriculum.get_node(("Level 1", "Physics")) == "PHYS101"
    assert curriculum.get_node(("NonExistent",)) is None


def test_save_raw_update_persists_and_deduplicates(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)

    assert save_raw_update(db_path, 101, {"update_id": 101, "text": "hello"}) is True
    assert save_raw_update(db_path, 101, {"update_id": 101, "text": "dup"}) is False


def test_submission_claim_is_atomic(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)
    store = SubmissionStore(db_path)

    sub_id = store.create_submission("100", "PHYS101", "Physics", 10, 20)
    claimed = store.claim_pending_submission(sub_id, "approving")
    assert claimed is not None
    assert claimed.status == "approving"
    assert store.claim_pending_submission(sub_id, "approving") is None


def test_forwarded_message_store_roundtrip(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)
    store = ForwardedMessageStore(db_path)

    assert store.get(999) is None
    store.save(999, "100", 12)
    assert store.get(999) == ("100", 12)


def test_user_store_get_all_chat_ids(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)
    store = UserStore(db_path)

    assert store.get_all_chat_ids() == ()
    store.upsert_user("200", full_name="Bob", username="bob")
    store.upsert_user("100", full_name="Ali", username="ali")
    assert store.get_all_chat_ids() == ("100", "200")


def test_user_store_reset_all_users(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)
    store = UserStore(db_path)

    store.upsert_user("100", full_name="Ali", username="ali")
    store.upsert_user("200", full_name="Sara", username="sara")
    store.update_path("100", ("Level 1",))
    store.update_state("100", "send_history")
    store.update_path("200", ("Level 2", "Math"))
    store.update_state("200", "choose_subject")

    assert store.reset_all_users() == 2

    u1 = store.get_user("100")
    u2 = store.get_user("200")
    assert u1 is not None and u1.path == () and u1.state == ""
    assert u2 is not None and u2.path == () and u2.state == ""
