"""Cryptographic helpers and thread-safe in-memory sliding-window rate limiting."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import deque


def digest_token(token: str) -> str:
    """Hash a bearer token with SHA-256 so raw tokens are never stored in SQLite."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_token(nbytes: int = 32) -> str:
    """Generate a URL-safe cryptographically strong random token."""
    return secrets.token_urlsafe(nbytes)


def constant_time_equals(a: str | None, b: str | None) -> bool:
    """Compare two secrets without timing leaks."""
    if a is None or b is None:
        return False
    return secrets.compare_digest(a, b)


class SlidingWindowRateLimiter:
    """Simple per-key sliding-window rate limiter suitable for single-process SQLite mode."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, *, now: float | None = None) -> bool:
        """Record a hit for key and return True if allowed, False if over limit."""
        if self.max_requests <= 0:
            return False
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                return False
            bucket.append(ts)
            return True

    def reset(self) -> None:
        """Clear all recorded rate-limit buckets."""
        with self._lock:
            self._hits.clear()
