from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables (and `.env` in dev)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    database_url: str = Field(min_length=1)
    frontend_base_url: str = "http://localhost:5173"
    secret_key: str = Field(min_length=1)
    login_code_pepper: str = Field(min_length=1)

    cookie_secure: bool = True
    access_token_ttl_seconds: int = Field(default=900, ge=60)
    refresh_token_ttl_days: int = Field(default=30, ge=1)
    setup_draft_ttl_hours: int = Field(default=168, ge=1)
    dose_window_default_minutes: int = Field(default=60, ge=15, le=240)
    snooze_default_minutes: int = Field(default=15, ge=5, le=60)

    login_max_failures: int = Field(default=5, ge=1)
    login_window_minutes: int = Field(default=15, ge=1)
    register_max_per_hour: int = Field(default=10, ge=1)
    elder_redeem_max_attempts: int = Field(default=10, ge=1)
    elder_redeem_window_minutes: int = Field(default=5, ge=1)
    elder_login_code_ttl_minutes: int = Field(default=5, ge=1)
    elder_login_code_max_attempts: int = Field(default=5, ge=1)
    elder_login_code_rate_limit: int = Field(default=5, ge=1)
    elder_login_code_window_minutes: int = Field(default=15, ge=1)
    elder_session_ttl_days: int = Field(default=365, ge=1)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
