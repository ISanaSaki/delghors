from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest

from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import (
    LOGIN_CODE_PATTERN,
    REFRESH_SECRET_PATTERN,
    InvalidAccessToken,
    create_access_token,
    decode_access_token,
    generate_elder_login_code,
    generate_elder_refresh_token,
    generate_refresh_token,
    hash_elder_login_code,
    hash_password,
    normalize_username,
    parse_refresh_token,
    tokens_match,
    validate_password_strength,
    validate_username,
    verify_password,
)

SECRET = "unit-test-secret-key-at-least-32-bytes"
BASE = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)


def test_password_hash_is_argon2id_with_unique_salts() -> None:
    first = hash_password("password-123")
    second = hash_password("password-123")

    assert first.startswith("$argon2id$")
    assert second.startswith("$argon2id$")
    assert first != second
    assert verify_password(first, "password-123")
    assert not verify_password(first, "wrong-password")
    assert not verify_password("not-a-hash", "password-123")


def test_username_and_password_validators() -> None:
    assert normalize_username("  Sara  ") == "sara"
    assert validate_username("  Sara  ") == "sara"
    for invalid in ("ab", "-bad", "has space", "bad!"):
        with pytest.raises(ValueError):
            validate_username(invalid)
    validate_password_strength("x" * 8)
    validate_password_strength("x" * 128)
    for invalid in ("x" * 7, "x" * 129):
        with pytest.raises(ValueError):
            validate_password_strength(invalid)


def test_refresh_token_roundtrip_and_rejects_malformed_values() -> None:
    session_id = uuid4()

    token = generate_refresh_token(session_id)

    parsed = parse_refresh_token(token)
    assert parsed == (session_id, token)
    for malformed in (
        "",
        "not-a-token",
        f"{session_id}",
        f"{session_id}.short",
        f"not-a-uuid.{'a' * 43}",
        f"{session_id}.{'a' * 43}.extra",
        f"{session_id}.{'a' * 42}é",
    ):
        assert parse_refresh_token(malformed) is None


def test_access_token_roundtrip_and_rejections() -> None:
    session_id = uuid4()
    token = create_access_token(
        session_id=session_id,
        actor_type="companion",
        now=BASE,
        ttl_seconds=900,
        secret_key=SECRET,
    )

    claims = decode_access_token(
        token, now=BASE + timedelta(seconds=899), secret_key=SECRET
    )
    assert claims.session_id == session_id
    assert claims.actor_type == "companion"
    refreshed = create_access_token(
        session_id=session_id,
        actor_type="companion",
        now=BASE,
        ttl_seconds=900,
        secret_key=SECRET,
    )
    assert refreshed != token

    with pytest.raises(InvalidAccessToken):
        decode_access_token(token, now=BASE + timedelta(seconds=900), secret_key=SECRET)
    with pytest.raises(InvalidAccessToken):
        decode_access_token(
            token, now=BASE, secret_key="another-secret-key-at-least-32-bytes"
        )
    with pytest.raises(InvalidAccessToken):
        decode_access_token(f"{token}x", now=BASE, secret_key=SECRET)

    wrong_use = jwt.encode(
        {
            "sid": str(session_id),
            "actor_type": "companion",
            "token_use": "refresh",
            "iat": int(BASE.timestamp()),
            "exp": int((BASE + timedelta(seconds=900)).timestamp()),
        },
        SECRET,
        algorithm="HS256",
    )
    with pytest.raises(InvalidAccessToken):
        decode_access_token(wrong_use, now=BASE, secret_key=SECRET)

    wrong_actor = jwt.encode(
        {
            "sid": str(session_id),
            "actor_type": "admin",
            "token_use": "access",
            "iat": int(BASE.timestamp()),
            "exp": int((BASE + timedelta(seconds=900)).timestamp()),
        },
        SECRET,
        algorithm="HS256",
    )
    with pytest.raises(InvalidAccessToken):
        decode_access_token(wrong_actor, now=BASE, secret_key=SECRET)


def test_tokens_match_is_safe_for_non_ascii_values() -> None:
    assert tokens_match("secret", "secret")
    assert tokens_match("مقدار", "مقدار")
    assert not tokens_match("secret", "other")
    assert not tokens_match("مقدار", "چیز دیگر")


def test_elder_login_code_preserves_leading_zero_and_hash_is_keyed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.core.security.secrets.randbelow", lambda _upper: 4821)

    code = generate_elder_login_code()

    assert code == "004821"
    assert len(code) == 6
    assert LOGIN_CODE_PATTERN.fullmatch(code)
    digest = hash_elder_login_code(code, pepper="pepper-one")
    assert len(digest) == 64
    assert digest == hash_elder_login_code(code, pepper="pepper-one")
    assert digest != hash_elder_login_code(code, pepper="pepper-two")
    assert digest != code


def test_elder_refresh_token_is_256_bit_opaque() -> None:
    token = generate_elder_refresh_token()
    other = generate_elder_refresh_token()

    assert len(token) == 43
    assert "." not in token
    assert REFRESH_SECRET_PATTERN.fullmatch(token)
    assert parse_refresh_token(token) is None
    assert token != other


def test_rate_limiter_sliding_window_retry_after_and_reset() -> None:
    limiter = SlidingWindowRateLimiter()

    assert limiter.consume("register", limit=2, window_seconds=60, now=BASE) is None
    assert limiter.consume("register", limit=2, window_seconds=60, now=BASE) is None
    assert (
        limiter.consume(
            "register", limit=2, window_seconds=60, now=BASE + timedelta(seconds=30)
        )
        == 30
    )
    assert (
        limiter.retry_after(
            "register", limit=2, window_seconds=60, now=BASE + timedelta(seconds=30)
        )
        == 30
    )

    limiter.record("login", window_seconds=60, now=BASE)
    limiter.record("login", window_seconds=60, now=BASE + timedelta(seconds=10))
    assert (
        limiter.retry_after(
            "login", limit=2, window_seconds=60, now=BASE + timedelta(seconds=20)
        )
        == 40
    )
    limiter.reset("login")
    assert (
        limiter.retry_after(
            "login", limit=2, window_seconds=60, now=BASE + timedelta(seconds=20)
        )
        is None
    )

    assert (
        limiter.consume(
            "register", limit=1, window_seconds=60, now=BASE + timedelta(seconds=61)
        )
        is None
    )
