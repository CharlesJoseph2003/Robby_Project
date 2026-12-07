from dataclasses import dataclass
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Robby Project API"
    cors_origins: list[str] = ["http://localhost:3000"]

    db_path: Path = BACKEND_DIR / "data" / "app.db"
    quotes_file: Path = PROJECT_ROOT / "quotes.json"
    events_file: Path = PROJECT_ROOT / "events.jsonl"
    sent_file: Path = PROJECT_ROOT / "sent.jsonl"


@dataclass(frozen=True)
class PolicySettings:
    """The numbers from the Robby Follow-Up Rules PRD, in one place so a
    shop can change them without touching the policy logic."""

    cooldown_hours: int = 48
    max_follow_ups: int = 3
    big_quote_threshold: float = 5000
    big_quote_quiet_days: int = 3


settings = Settings()
policy_settings = PolicySettings()
