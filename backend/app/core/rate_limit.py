from collections import defaultdict, deque
from collections.abc import Callable
from threading import Lock
from time import monotonic

from app.core.config import get_settings
from fastapi import HTTPException, Request


class InProcessRateLimiter:
    """Small per-instance limiter; production ingress should enforce a second global limit."""

    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str, limit: int, window_seconds: int = 60) -> None:
        now = monotonic()
        with self._lock:
            events = self._events[key]
            while events and events[0] <= now - window_seconds:
                events.popleft()
            if len(events) >= limit:
                retry_after = max(1, int(window_seconds - (now - events[0])))
                raise HTTPException(
                    status_code=429,
                    detail="Too many requests. Try again later.",
                    headers={"Retry-After": str(retry_after)},
                )
            events.append(now)

    def reset(self) -> None:
        """Clear process-local counters (used when isolating application tests)."""
        with self._lock:
            self._events.clear()


_limiter = InProcessRateLimiter()


def reset_rate_limits() -> None:
    _limiter.reset()


def rate_limit(name: str, limit_getter: Callable[[], int]):
    def dependency(request: Request) -> None:
        client = request.client.host if request.client else "unknown"
        _limiter.check(f"{name}:{client}", limit_getter())

    return dependency


login_rate_limit = rate_limit(
    "login", lambda: get_settings().login_rate_limit_per_minute
)
join_rate_limit = rate_limit("join", lambda: get_settings().join_rate_limit_per_minute)
upload_rate_limit = rate_limit(
    "upload", lambda: get_settings().upload_rate_limit_per_minute
)
