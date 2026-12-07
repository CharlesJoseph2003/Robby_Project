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


settings = Settings()
