from pathlib import Path
from unittest.mock import patch

from main import create_app
from settings import Settings


def _make_test_settings(tmp_path: Path, webhook_secret: str = "secret123") -> Settings:
    data_dir = tmp_path / "Data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "Map.json").write_text("{}", encoding="utf-8")
    return Settings(
        bot_token="123:ABC",
        admin_id="1",
        source_channel_id="-1001",
        msgs_group_id="-1002",
        webhook_url="https://example.com/webhook",
        webhook_secret=webhook_secret,
        data_dir=data_dir,
    )


def test_health_endpoint(tmp_path: Path) -> None:
    app = create_app(_make_test_settings(tmp_path))
    client = app.test_client()
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.data == b"ok"


def test_webhook_rejects_invalid_secret(tmp_path: Path) -> None:
    app = create_app(_make_test_settings(tmp_path, webhook_secret="my-secret"))
    client = app.test_client()
    resp = client.post(
        "/webhook",
        json={"update_id": 1},
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
    )
    assert resp.status_code == 403


def test_webhook_rejects_malformed_payload(tmp_path: Path) -> None:
    app = create_app(_make_test_settings(tmp_path, webhook_secret="my-secret"))
    client = app.test_client()
    resp = client.post(
        "/webhook",
        json={"not_an_update": True},
        headers={"X-Telegram-Bot-Api-Secret-Token": "my-secret"},
    )
    assert resp.status_code == 400


def test_webhook_accepts_valid_update(tmp_path: Path) -> None:
    app = create_app(_make_test_settings(tmp_path, webhook_secret="my-secret"))
    client = app.test_client()
    resp = client.post(
        "/webhook",
        json={"update_id": 42},
        headers={"X-Telegram-Bot-Api-Secret-Token": "my-secret"},
    )
    assert resp.status_code == 200
    assert resp.data == b"ok"


def test_webhook_rejects_when_expected_secret_is_empty(tmp_path: Path) -> None:
    app = create_app(_make_test_settings(tmp_path, webhook_secret=""))
    client = app.test_client()
    resp = client.post("/webhook", json={"update_id": 1})
    assert resp.status_code == 403


def test_webhook_deduplicates_update_id(tmp_path: Path) -> None:
    app = create_app(_make_test_settings(tmp_path, webhook_secret="my-secret"))
    client = app.test_client()
    payload = {
        "update_id": 77,
        "message": {
            "message_id": 1,
            "chat": {"id": 100, "type": "private"},
            "from": {"first_name": "Ali"},
            "text": "/start",
        },
    }
    headers = {"X-Telegram-Bot-Api-Secret-Token": "my-secret"}

    with patch("main.BotHandler.handle_update") as mock_handle:
        resp1 = client.post("/webhook", json=payload, headers=headers)
        resp2 = client.post("/webhook", json=payload, headers=headers)

    assert resp1.status_code == 200
    assert resp2.status_code == 200
    assert mock_handle.call_count == 1
