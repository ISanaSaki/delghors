from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.timezones import (
    horizon_end_utc,
    late_until_utc,
    local_datetime_to_utc,
    local_day_bounds_utc,
)

NEW_YORK = ZoneInfo("America/New_York")


def test_nonexistent_local_time_returns_none_on_spring_forward() -> None:
    assert local_datetime_to_utc(datetime(2026, 3, 8, 2, 30), NEW_YORK) is None
    assert local_datetime_to_utc(datetime(2026, 3, 8, 1, 30), NEW_YORK) == datetime(
        2026, 3, 8, 6, 30, tzinfo=UTC
    )
    assert local_datetime_to_utc(datetime(2026, 3, 8, 3, 30), NEW_YORK) == datetime(
        2026, 3, 8, 7, 30, tzinfo=UTC
    )


def test_ambiguous_local_time_uses_earlier_instant_on_fall_back() -> None:
    assert local_datetime_to_utc(datetime(2026, 11, 1, 1, 30), NEW_YORK) == datetime(
        2026, 11, 1, 5, 30, tzinfo=UTC
    )


def test_day_bounds_horizon_and_late_cutoff_respect_dst() -> None:
    start, end = local_day_bounds_utc(date(2026, 11, 1), NEW_YORK)
    assert start == datetime(2026, 11, 1, 4, 0, tzinfo=UTC)
    assert end == datetime(2026, 11, 2, 5, 0, tzinfo=UTC)
    assert end - start == timedelta(hours=25)

    now = datetime(2026, 3, 7, 12, 0, tzinfo=UTC)
    assert horizon_end_utc(now, NEW_YORK) == datetime(
        2026, 3, 15, 3, 59, 59, tzinfo=UTC
    )
    deadline = datetime(2026, 3, 8, 6, 30, tzinfo=UTC)
    assert late_until_utc(deadline, NEW_YORK) == datetime(
        2026, 3, 9, 3, 59, 59, tzinfo=UTC
    )
