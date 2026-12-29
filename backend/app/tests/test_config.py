from pathlib import Path

from pydantic import ValidationError

from app.core.config import Settings, get_settings

BACKEND_DIR = Path(__file__).resolve().parents[2]


def test_settings_are_required_and_defaults_apply(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/db")
    monkeypatch.setenv("SECRET_KEY", "s")
    monkeypatch.setenv("LOGIN_CODE_PEPPER", "p")
    for name in (
        "FRONTEND_BASE_URL",
        "COOKIE_SECURE",
        "ACCESS_TOKEN_TTL_SECONDS",
        "REFRESH_TOKEN_TTL_DAYS",
        "SETUP_DRAFT_TTL_HOURS",
        "DOSE_WINDOW_DEFAULT_MINUTES",
        "SNOOZE_DEFAULT_MINUTES",
        "LOGIN_MAX_FAILURES",
        "LOGIN_WINDOW_MINUTES",
        "REGISTER_MAX_PER_HOUR",
        "ELDER_REDEEM_MAX_ATTEMPTS",
        "ELDER_REDEEM_WINDOW_MINUTES",
        "ELDER_LOGIN_CODE_TTL_MINUTES",
        "ELDER_LOGIN_CODE_MAX_ATTEMPTS",
        "ELDER_LOGIN_CODE_RATE_LIMIT",
        "ELDER_LOGIN_CODE_WINDOW_MINUTES",
        "ELDER_SESSION_TTL_DAYS",
    ):
        monkeypatch.delenv(name, raising=False)

    settings = Settings(_env_file=None)

    assert settings.database_url == "postgresql+asyncpg://u:p@localhost:5432/db"
    assert settings.frontend_base_url == "http://localhost:5173"
    assert settings.cookie_secure is True
    assert settings.access_token_ttl_seconds == 900
    assert settings.refresh_token_ttl_days == 30
    assert settings.setup_draft_ttl_hours == 168
    assert settings.dose_window_default_minutes == 60
    assert settings.snooze_default_minutes == 15
    assert settings.login_max_failures == 5
    assert settings.login_window_minutes == 15
    assert settings.register_max_per_hour == 10
    assert settings.elder_redeem_max_attempts == 10
    assert settings.elder_redeem_window_minutes == 5
    assert settings.elder_login_code_ttl_minutes == 5
    assert settings.elder_login_code_max_attempts == 5
    assert settings.elder_login_code_rate_limit == 5
    assert settings.elder_login_code_window_minutes == 15
    assert settings.elder_session_ttl_days == 365


def test_settings_require_secrets(monkeypatch) -> None:
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("LOGIN_CODE_PEPPER", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/db")

    try:
        Settings(_env_file=None)
    except ValidationError as exc:
        fields = {error["loc"][0] for error in exc.errors()}
        assert fields == {"secret_key", "login_code_pepper"}
    else:
        raise AssertionError("Settings should reject missing secrets")


def test_get_settings_is_cached(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/db")
    monkeypatch.setenv("SECRET_KEY", "s")
    monkeypatch.setenv("LOGIN_CODE_PEPPER", "p")
    get_settings.cache_clear()
    try:
        assert get_settings() is get_settings()
    finally:
        get_settings.cache_clear()


def test_env_example_lists_names_only() -> None:
    lines = [
        line.strip()
        for line in (BACKEND_DIR / ".env.example")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]

    assert lines == [
        "DATABASE_URL",
        "FRONTEND_BASE_URL",
        "SECRET_KEY",
        "LOGIN_CODE_PEPPER",
        "COOKIE_SECURE",
        "ACCESS_TOKEN_TTL_SECONDS",
        "REFRESH_TOKEN_TTL_DAYS",
        "SETUP_DRAFT_TTL_HOURS",
        "DOSE_WINDOW_DEFAULT_MINUTES",
        "SNOOZE_DEFAULT_MINUTES",
        "LOGIN_MAX_FAILURES",
        "LOGIN_WINDOW_MINUTES",
        "REGISTER_MAX_PER_HOUR",
        "ELDER_REDEEM_MAX_ATTEMPTS",
        "ELDER_REDEEM_WINDOW_MINUTES",
        "ELDER_LOGIN_CODE_TTL_MINUTES",
        "ELDER_LOGIN_CODE_MAX_ATTEMPTS",
        "ELDER_LOGIN_CODE_RATE_LIMIT",
        "ELDER_LOGIN_CODE_WINDOW_MINUTES",
        "ELDER_SESSION_TTL_DAYS",
    ]
    assert all("=" not in line for line in lines)
