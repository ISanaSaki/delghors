from datetime import UTC, datetime
from typing import Annotated

from pydantic import PlainSerializer


def to_utc_z(value: datetime) -> str:
    """Format a timezone-aware datetime as UTC ISO 8601 with a trailing Z."""
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


UtcDatetime = Annotated[
    datetime,
    PlainSerializer(to_utc_z, return_type=str, when_used="json"),
]
