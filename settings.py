import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


@dataclass(frozen=True)
class Settings:
    bot_token: str
    admin_id: str
    source_channel_id: str
    msgs_group_id: str
    webhook_url: str = ""
    webhook_secret: str = ""
    data_dir: Path = BASE_DIR / "Data"

    @property
    def data_file(self) -> Path:
        return self.data_dir / "Data.json"

    @property
    def map_file(self) -> Path:
        return self.data_dir / "Map.json"

    @property
    def db_file(self) -> Path:
        return self.data_dir / "bot.db"


def load_settings(env_file: Path | None = None) -> Settings:
    load_dotenv(dotenv_path=env_file or (BASE_DIR / ".env"))

    raw_data_dir = os.getenv("DATA_DIR", "").strip()
    data_dir = Path(raw_data_dir) if raw_data_dir else BASE_DIR / "Data"

    return Settings(
        bot_token=_require_env("BOT_TOKEN"),
        admin_id=_require_env("ADMIN_ID"),
        source_channel_id=_require_env("SOURCE_CHANNEL_ID"),
        msgs_group_id=_require_env("MSGS_GROUP_ID"),
        webhook_url=os.getenv("WEBHOOK_URL", "").strip(),
        webhook_secret=os.getenv("WEBHOOK_SECRET", "").strip(),
        data_dir=data_dir,
    )
