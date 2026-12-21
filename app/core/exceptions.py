"""Domain exceptions shared by services, REST routes, and MCP tool handlers."""

from __future__ import annotations


class TwiggyError(Exception):
    """Base error with an associated HTTP status code."""

    status_code: int = 400

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        if status_code is not None:
            self.status_code = status_code


class ValidationError(TwiggyError):
    status_code = 400


class UnauthorizedError(TwiggyError):
    status_code = 401


class ForbiddenError(TwiggyError):
    status_code = 403


class NotFoundError(TwiggyError):
    status_code = 404


class ConflictError(TwiggyError):
    status_code = 409


class RateLimitError(TwiggyError):
    status_code = 429
