"""Custom application exception hierarchy."""

from typing import Any


class AppException(Exception):
    """Base exception for all domain and application errors."""

    status_code: int = 500
    error_code: str = "INTERNAL_SERVER_ERROR"
    message: str = "An unexpected error occurred."

    def __init__(
        self,
        message: str | None = None,
        error_code: str | None = None,
        status_code: int | None = None,
        details: Any = None,
    ) -> None:
        self.message = message or self.message
        self.error_code = error_code or self.error_code
        self.status_code = status_code or self.status_code
        self.details = details
        super().__init__(self.message)


class ValidationException(AppException):
    """Raised when input validation fails."""

    status_code = 422
    error_code = "VALIDATION_ERROR"
    message = "Validation failed."


class InvalidCredentialsException(AppException):
    """Raised when authentication credentials are invalid."""

    status_code = 401
    error_code = "INVALID_CREDENTIALS"
    message = "Invalid phone number or password."


class UnauthorizedException(AppException):
    """Raised when authentication is missing, expired, or invalid."""

    status_code = 401
    error_code = "UNAUTHORIZED"
    message = "Authentication required."


class ForbiddenException(AppException):
    """Raised when an authenticated user lacks required permissions."""

    status_code = 403
    error_code = "FORBIDDEN"
    message = "You do not have permission to perform this action."


class NotFoundException(AppException):
    """Raised when a requested resource does not exist."""

    status_code = 404
    error_code = "RESOURCE_NOT_FOUND"
    message = "Requested resource was not found."


class DuplicateRecordException(AppException):
    """Raised when attempting to create a duplicate unique record."""

    status_code = 409
    error_code = "DUPLICATE_RECORD"
    message = "A record with the provided identifier already exists."


class BusinessRuleException(AppException):
    """Raised when a domain or business rule is violated."""

    status_code = 400
    error_code = "BUSINESS_RULE_VIOLATION"
    message = "Operation violates a business rule."


class DatabaseConnectionException(AppException):
    """Raised when the database is unreachable."""

    status_code = 503
    error_code = "DATABASE_CONNECTION_ERROR"
    message = "Database service is temporarily unavailable."


class DatabaseIntegrityException(AppException):
    """Raised when a database integrity constraint is violated."""

    status_code = 409
    error_code = "DATABASE_INTEGRITY_ERROR"
    message = "Database integrity constraint violated."


class RateLimitException(AppException):
    """Raised when a client exceeds the allowed request rate."""

    status_code = 429
    error_code = "RATE_LIMIT_EXCEEDED"
    message = "Too many requests. Please try again later."


class InternalServerException(AppException):
    """Raised for unexpected internal errors."""

    status_code = 500
    error_code = "INTERNAL_SERVER_ERROR"
    message = "An unexpected internal error occurred."
