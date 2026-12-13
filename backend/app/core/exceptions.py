from __future__ import annotations

from typing import Any


class StemForgeError(Exception):
    """Base structured application error."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


class NotFoundError(StemForgeError):
    def __init__(self, message: str = "Resource not found", details: Any = None) -> None:
        super().__init__(code="not_found", message=message, status_code=404, details=details)


class ValidationError(StemForgeError):
    def __init__(self, message: str, code: str = "validation_error", details: Any = None) -> None:
        super().__init__(code=code, message=message, status_code=400, details=details)


class PayloadTooLargeError(StemForgeError):
    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(
            code="payload_too_large",
            message=message,
            status_code=413,
            details=details,
        )


class RateLimitError(StemForgeError):
    def __init__(self, message: str = "Too many requests", details: Any = None) -> None:
        super().__init__(
            code="rate_limit_exceeded",
            message=message,
            status_code=429,
            details=details,
        )


class ConflictError(StemForgeError):
    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(code="conflict", message=message, status_code=409, details=details)
