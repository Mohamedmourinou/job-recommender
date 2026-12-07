from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    cohere_api_key: str | None = None
    chat_model: str = "command-a-03-2025"
    embed_model: str = "embed-v4.0"
    adzuna_app_id: str | None = None
    adzuna_app_key: str | None = None

    db_path: Path = ROOT / "data" / "jobs.db"
    cv_dir: Path = ROOT / "private"  # the user's CV: never committed
    master_cv_path: Path = ROOT / "private" / "cv_maitre.json"  # every experience and project, see samples/
    alerts_dir: Path = ROOT / "data" / "alertes"

    # What to search: one Adzuna query per line, all restricted to internships afterwards.
    searches: list[str] = [
        "stage data scientist",
        "stage data engineer",
        "stage data analyst",
        "stage machine learning",
        "stage intelligence artificielle",
        "stage IA générative LLM",
        "stage NLP",
        "stagiaire data",
    ]
    where: str = ""  # empty: all of France
    max_days_old: int = 30
    alert_min_score: float = 0.55
    follow_up_days: int = 7
    # Optional e-mail for the daily alert (e.g. a Gmail app password).
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    alert_to: str | None = None
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3003"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
