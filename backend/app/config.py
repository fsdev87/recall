import uuid
from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    # The repo-root .env is the documented location; backend/.env overrides it if present.
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    database_url: str = ""
    groq_api_key: str = ""
    gemini_api_key: str = ""
    # The second Gemini key for offline scripts. The app never reads it.
    gemini_eval_api_key: str = ""
    google_service_account_json: str = ""
    google_calendar_id: str = ""
    frontend_origin: str = ""
    # Vercel preview deployments of this project only (one per pull request), so previews can call the API.
    frontend_origin_regex: str = r"https://recall-[a-z0-9]+-mustafa-farazs-projects\.vercel\.app"
    demo_user_id: uuid.UUID = uuid.UUID("00000000-0000-4000-8000-000000000001")

    whisper_model: str = "whisper-large-v3"
    gemini_model: str = "gemini-3.5-flash-lite"
    # Used only once gemini_model's daily free quota is gone. Evaluation always switches it off.
    gemini_fallback_model: str = "gemini-3.1-flash-lite"
    # text-embedding-004 was shut down on 2026-01-14; this is Google's replacement, used at 768 dims.
    embedding_model: str = "gemini-embedding-2"
    # "today" and "last Tuesday" depend on the user's wall clock, not on UTC.
    app_timezone: str = "Asia/Karachi"
    upload_dir: Path = BACKEND_DIR / "uploads"
    # "ocr" is the baseline engine and needs requirements-dev.txt.
    screenshot_engine: Literal["vlm", "ocr"] = "vlm"
    # An API request cannot wait long. Evaluation runs raise both and switch the cache on.
    llm_max_attempts: int = 4
    llm_max_wait_s: float = 15
    llm_cache_dir: Path | None = None

    # Sign-in. With no AUTH_SECRET the API runs as the demo user: tests and local development.
    # Production sets it, and then every request needs a token.
    auth_secret: str = ""
    auth_token_days: int = 14
    allow_signup: bool = True

    # Uploads: local | database | supabase.
    storage_backend: Literal["local", "database", "supabase"] = "local"
    supabase_url: str = ""
    supabase_service_key: str = ""
    storage_bucket: str = "recall-uploads"

    # Email for F6 reminders and F7 reflections. Unset: nothing is sent, the app shows them instead.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""
    # Protects /jobs/* (called by the scheduler in GitHub Actions). Unset: the job endpoints are off.
    jobs_secret: str = ""
    public_app_url: str = ""

    @property
    def auth_enabled(self) -> bool:
        return bool(self.auth_secret)

    @property
    def mail_enabled(self) -> bool:
        return bool(self.smtp_host and self.mail_from)

    @field_validator("database_url")
    @classmethod
    def use_psycopg3(cls, url: str) -> str:
        """Supabase shows postgresql:// URLs, which SQLAlchemy would send to psycopg2."""
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.app_timezone)

    @property
    def cors_origins(self) -> list[str]:
        configured = [o.strip().rstrip("/") for o in self.frontend_origin.split(",") if o.strip()]
        return list(dict.fromkeys(["http://localhost:3000", *configured]))

    @property
    def app_url(self) -> str:
        """The web app's address for links: PUBLIC_APP_URL, else the first FRONTEND_ORIGIN, else localhost."""
        return self.public_app_url.rstrip("/") or self.cors_origins[:2][-1]

    @property
    def service_account_path(self) -> Path | None:
        if not self.google_service_account_json:
            return None
        return ROOT_DIR / self.google_service_account_json  # absolute paths pass through unchanged


@lru_cache
def get_settings() -> Settings:
    return Settings()
