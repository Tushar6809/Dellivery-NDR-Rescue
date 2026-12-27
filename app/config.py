import os
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded once from environment / .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "local"
    base_url: str = "http://localhost:8000"
    database_url: str = "sqlite:///./local.db"

    tms_base_url: str = "https://tms-sandbox.example.com"
    tms_api_key: str = ""
    tms_rate_per_min: int = 28
    tms_timeout_seconds: int = 10
    tms_max_retries: int = 3

    llm_provider: str = "gemini"
    llm_api_key: str = ""
    llm_model: str = "gemini-2.5-flash"
    llm_timeout_seconds: int = 20
    max_tokens_per_conversation: int = 40000

    eval_mode: bool = True
    eval_admin_token: str = ""

    console_user: str = "ops"
    @property
    def console_password(self) -> str | None:
        return os.environ.get("CONSOLE_PASSWORD")

    session_secret: str = "dev-session-secret-change-in-prod"

    reminder_after_hours: int = 6
    delivery_windows: str = "10:00-13:00,13:00-18:00,18:00-21:00"
    pincode_check_enabled: bool = True
    voice_call_enabled: bool = False
    default_language: str = "hi-Latn"

    log_level: str = "INFO"
    sentry_dsn: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
