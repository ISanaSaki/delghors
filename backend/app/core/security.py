import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,31}$")
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128
REFRESH_SECRET_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")
LOGIN_CODE_PATTERN = re.compile(r"^[0-9]{6}$")

_password_hasher = PasswordHasher(type=Type.ID)


class InvalidAccessToken(Exception):
    """Raised when a bearer access token cannot be trusted."""


@dataclass(frozen=True)
class AccessTokenClaims:
    session_id: UUID
    actor_type: str


def normalize_username(value: str) -> str:
    return value.strip().lower()


def validate_username(value: str) -> str:
    normalized = normalize_username(value)
    if not USERNAME_PATTERN.fullmatch(normalized):
        raise ValueError("invalid username")
    return normalized


def validate_password_strength(value: str) -> None:
    if not PASSWORD_MIN_LENGTH <= len(value) <= PASSWORD_MAX_LENGTH:
        raise ValueError("invalid password length")


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_refresh_token(session_id: UUID) -> str:
    """Create an opaque refresh token that can locate its session for reuse checks."""
    secret = secrets.token_urlsafe(32)
    return f"{session_id}.{secret}"


def parse_refresh_token(token: str) -> tuple[UUID, str] | None:
    parts = token.split(".")
    if len(parts) != 2 or not REFRESH_SECRET_PATTERN.fullmatch(parts[1]):
        return None
    try:
        session_id = UUID(parts[0])
    except ValueError:
        return None
    return session_id, token


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def generate_elder_login_code() -> str:
    """Return a cryptographically random 6-digit code, preserving leading zeros."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_elder_login_code(code: str, *, pepper: str) -> str:
    """Keyed HMAC-SHA-256 hash used to store elder sign-in codes."""
    return hmac.new(
        pepper.encode("utf-8"), code.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def generate_elder_refresh_token() -> str:
    """Return a 256-bit opaque refresh credential for a stable elder session."""
    return secrets.token_urlsafe(32)


def create_access_token(
    *,
    session_id: UUID,
    actor_type: str,
    now: datetime,
    ttl_seconds: int,
    secret_key: str,
) -> str:
    issued_at = int(now.timestamp())
    payload = {
        "sid": str(session_id),
        "actor_type": actor_type,
        "token_use": "access",
        "jti": secrets.token_urlsafe(12),
        "iat": issued_at,
        "exp": issued_at + ttl_seconds,
    }
    return jwt.encode(payload, secret_key, algorithm="HS256")


def decode_access_token(
    token: str, *, now: datetime, secret_key: str
) -> AccessTokenClaims:
    try:
        payload = jwt.decode(
            token,
            secret_key,
            algorithms=["HS256"],
            options={
                "verify_exp": False,
                "verify_iat": False,
                "require": ["sid", "actor_type", "token_use", "iat", "exp"],
            },
        )
    except jwt.InvalidTokenError as exc:
        raise InvalidAccessToken from exc

    if payload.get("token_use") != "access":
        raise InvalidAccessToken
    actor_type = payload.get("actor_type")
    if actor_type not in ("companion", "elder"):
        raise InvalidAccessToken
    expires_at = payload.get("exp")
    if not isinstance(expires_at, int | float) or now.timestamp() >= expires_at:
        raise InvalidAccessToken
    try:
        session_id = UUID(str(payload["sid"]))
    except (ValueError, KeyError) as exc:
        raise InvalidAccessToken from exc
    return AccessTokenClaims(session_id=session_id, actor_type=str(actor_type))


def tokens_match(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))
