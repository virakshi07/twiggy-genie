"""Request-scoped user identity stored safely in a ContextVar."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from app.core.exceptions import UnauthorizedError

current_uid: ContextVar[str | None] = ContextVar("current_uid", default=None)


def get_current_uid() -> str:
    """Return the authenticated user digest for the current request."""
    uid = current_uid.get()
    if not uid:
        raise UnauthorizedError("Authentication required")
    return uid


@contextmanager
def scoped_uid(uid: str) -> Iterator[None]:
    """Bind a user digest for the duration of a request and always reset it."""
    token = current_uid.set(uid)
    try:
        yield
    finally:
        current_uid.reset(token)
