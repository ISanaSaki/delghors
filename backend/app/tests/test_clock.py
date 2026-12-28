from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.core.clock import ensure_utc, utc_now


def test_utc_now_is_timezone_aware_utc() -> None:
    now = utc_now()

    assert now.tzinfo is UTC
    assert now.utcoffset() == timedelta(0)


def test_ensure_utc_converts_offset_datetime() -> None:
    tehran_like = datetime(
        2026, 12, 28, 12, 0, tzinfo=timezone(timedelta(hours=3, minutes=30))
    )

    converted = ensure_utc(tehran_like)

    assert converted == datetime(2026, 12, 28, 8, 30, tzinfo=UTC)
    assert converted.tzinfo is UTC


def test_ensure_utc_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        ensure_utc(datetime(2026, 12, 28, 12, 0))
