from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def get_timezone(name: str) -> ZoneInfo:
    """Return an IANA time zone or raise ValueError for an invalid name."""
    if not name or len(name) > 64:
        raise ValueError("invalid time zone name")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("invalid time zone name") from exc


def local_datetime_to_utc(naive_local: datetime, tz: ZoneInfo) -> datetime | None:
    """Convert a local wall datetime to UTC; return None for a nonexistent time."""
    if naive_local.tzinfo is not None:
        naive_local = naive_local.replace(tzinfo=None)
    aware = naive_local.replace(tzinfo=tz, fold=0)
    utc_value = aware.astimezone(UTC)
    roundtrip = utc_value.astimezone(tz).replace(tzinfo=None)
    if roundtrip != naive_local:
        return None
    return utc_value


def _first_valid_utc(naive_local: datetime, tz: ZoneInfo) -> datetime:
    instant = local_datetime_to_utc(naive_local, tz)
    if instant is not None:
        return instant
    for minute in range(1, 24 * 60):
        instant = local_datetime_to_utc(naive_local + timedelta(minutes=minute), tz)
        if instant is not None:
            return instant
    raise ValueError("no valid local time on this date")


def local_day_bounds_utc(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Return the UTC instants bounding one profile-local calendar date."""
    start_naive = datetime.combine(day, time(0, 0))
    end_naive = datetime.combine(day + timedelta(days=1), time(0, 0))
    return (
        _first_valid_utc(start_naive, tz),
        _first_valid_utc(end_naive, tz),
    )


def horizon_end_utc(now: datetime, tz: ZoneInfo) -> datetime:
    """Return 23:59:59 local on profile_today + 7 days, converted to UTC."""
    horizon_date = now.astimezone(tz).date() + timedelta(days=7)
    naive = datetime.combine(horizon_date, time(23, 59, 59))
    return _first_valid_utc(naive, tz)


def late_until_utc(deadline_at: datetime, tz: ZoneInfo) -> datetime:
    """Return 23:59:59 local on the deadline's profile-local date, in UTC."""
    local_date = deadline_at.astimezone(tz).date()
    naive = datetime.combine(local_date, time(23, 59, 59))
    return _first_valid_utc(naive, tz)
