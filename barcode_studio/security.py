"""Security utilities: CSRF protection and sliding-window rate limiting."""

from __future__ import annotations

import hmac
import secrets
import threading
import time
from collections import OrderedDict, deque
from functools import wraps
from typing import Callable

from flask import current_app, jsonify, request, session


def get_csrf_token() -> str:
    """Return the current session's CSRF token, generating one if absent."""
    token = session.get("_csrf_token")
    if not isinstance(token, str) or len(token) < 32:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf_request() -> bool:
    """Verify the CSRF token on state-changing requests."""
    expected = session.get("_csrf_token")
    if not isinstance(expected, str) or not expected:
        return False
    supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token") or ""
    if not isinstance(supplied, str) or not supplied:
        return False
    return hmac.compare_digest(expected, supplied)


def parse_rate_limit(spec: str) -> tuple[int, int]:
    """Parse '<count>/<seconds>' rate limit specification."""
    parts = spec.strip().split("/")
    if len(parts) != 2:
        raise ValueError(f"Invalid rate limit specification: '{spec}'")
    limit = int(parts[0])
    window = int(parts[1])
    if limit <= 0 or window <= 0:
        raise ValueError(f"Rate limit values must be positive: '{spec}'")
    return limit, window


class SlidingWindowRateLimiter:
    """Thread-safe, bounded in-memory sliding-window rate limiter.

    Note: State is per-process; multi-worker deployments multiply effective limits
    by the number of worker processes.
    """

    def __init__(self, max_buckets: int = 10_000) -> None:
        self._buckets: OrderedDict[str, tuple[deque[float], float]] = OrderedDict()
        self._max_buckets = max(1, max_buckets)
        self._lock = threading.Lock()
        self._ops = 0

    def _cleanup_expired_locked(self, now: float) -> None:
        expired_keys = [
            k for k, (bucket, expires_at) in self._buckets.items()
            if expires_at <= now or not bucket
        ]
        for k in expired_keys:
            del self._buckets[k]

    def is_allowed(
        self,
        key: str,
        limit: int,
        window_seconds: int,
        max_buckets: int | None = None,
    ) -> tuple[bool, int]:
        """Check whether a request is within the rate limit.

        Returns (allowed, retry_after_seconds).
        """
        now = time.monotonic()
        cutoff = now - window_seconds
        cap = max(1, max_buckets) if max_buckets is not None else self._max_buckets

        with self._lock:
            self._ops += 1
            if self._ops % 64 == 0 or len(self._buckets) >= cap:
                self._cleanup_expired_locked(now)

            entry = self._buckets.get(key)
            if entry is None:
                while len(self._buckets) >= cap:
                    self._buckets.popitem(last=False)
                bucket: deque[float] = deque()
            else:
                bucket, _ = entry
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()

            if len(bucket) >= limit:
                retry_after = max(1, int(bucket[0] + window_seconds - now) + 1)
                self._buckets[key] = (bucket, bucket[-1] + window_seconds)
                self._buckets.move_to_end(key)
                return False, retry_after

            bucket.append(now)
            self._buckets[key] = (bucket, now + window_seconds)
            self._buckets.move_to_end(key)
            return True, 0

    def bucket_count(self) -> int:
        """Return the current number of tracked client buckets."""
        with self._lock:
            return len(self._buckets)

    def reset(self) -> None:
        """Clear all tracked rate-limit buckets."""
        with self._lock:
            self._buckets.clear()
            self._ops = 0


rate_limiter = SlidingWindowRateLimiter()


def rate_limit(config_key: str, default_spec: str) -> Callable:
    """Decorator enforcing per-IP sliding-window rate limiting on an endpoint."""

    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not current_app.config.get("RATE_LIMIT_ENABLED", True):
                return fn(*args, **kwargs)

            spec = str(current_app.config.get(config_key, default_spec))
            limit, window = parse_rate_limit(spec)
            max_buckets = int(current_app.config.get("RATE_LIMIT_MAX_BUCKETS", 10_000))
            client_ip = request.remote_addr or "unknown"
            bucket_key = f"{config_key}:{client_ip}"

            allowed, retry_after = rate_limiter.is_allowed(
                bucket_key, limit, window, max_buckets=max_buckets
            )
            if not allowed:
                response = jsonify({
                    "error": "Too many requests. Please wait a moment and try again.",
                })
                response.status_code = 429
                response.headers["Retry-After"] = str(retry_after)
                return response

            return fn(*args, **kwargs)

        return wrapper

    return decorator
