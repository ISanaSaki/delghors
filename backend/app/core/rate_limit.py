import math
import threading
from collections import deque
from datetime import datetime


class SlidingWindowRateLimiter:
    """In-process sliding-window limiter (phase 1 has no Redis)."""

    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, window_seconds: float, now_ts: float) -> deque[float]:
        events = self._events.setdefault(key, deque())
        cutoff = now_ts - window_seconds
        while events and events[0] <= cutoff:
            events.popleft()
        if not events:
            self._events.pop(key, None)
            events = self._events.setdefault(key, deque())
        return events

    def retry_after(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        now: datetime,
    ) -> int | None:
        now_ts = now.timestamp()
        with self._lock:
            events = self._prune(key, window_seconds, now_ts)
            if len(events) < limit:
                return None
            remaining = events[0] + window_seconds - now_ts
            return max(1, math.ceil(remaining))

    def record(self, key: str, *, window_seconds: int, now: datetime) -> None:
        now_ts = now.timestamp()
        with self._lock:
            events = self._prune(key, window_seconds, now_ts)
            events.append(now_ts)

    def consume(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        now: datetime,
    ) -> int | None:
        now_ts = now.timestamp()
        with self._lock:
            events = self._prune(key, window_seconds, now_ts)
            if len(events) >= limit:
                remaining = events[0] + window_seconds - now_ts
                return max(1, math.ceil(remaining))
            events.append(now_ts)
            return None

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


rate_limiter = SlidingWindowRateLimiter()


def reset_rate_limits() -> None:
    rate_limiter.clear()
