"""Centralized FastAPI exception handlers."""

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

from app.core.exceptions import AppException
from app.core.logging import get_logger, request_id_ctx

logger = get_logger(__name__)


def _build_error_response(
    status_code: int,
    error_code: str,
    message: str,
    details: Any = None,
) -> JSONResponse:
    """Build a consistent JSON error payload with request ID."""
    error_payload: dict[str, Any] = {
        "code": error_code,
        "message": message,
    }
    if details is not None:
        error_payload["details"] = details

    return JSONResponse(
        status_code=status_code,
        content={
            "success": False,
            "error": error_payload,
            "request_id": request_id_ctx.get("-"),
        },
    )


async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    """Handle custom application exceptions."""
    if exc.status_code >= 500:
        logger.error(
            "Application error",
            extra={
                "extra_fields": {
                    "path": request.url.path,
                    "error_code": exc.error_code,
                    "status_code": exc.status_code,
                }
            },
        )
    else:
        logger.warning(
            "Client error",
            extra={
                "extra_fields": {
                    "path": request.url.path,
                    "error_code": exc.error_code,
                    "status_code": exc.status_code,
                }
            },
        )
    return _build_error_response(
        status_code=exc.status_code,
        error_code=exc.error_code,
        message=exc.message,
        details=exc.details,
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Handle Pydantic and FastAPI request validation errors."""
    formatted_errors = [
        {
            "field": ".".join(str(loc) for loc in err.get("loc", [])),
            "message": err.get("msg", "Invalid value"),
            "type": err.get("type", "validation_error"),
        }
        for err in exc.errors()
    ]
    logger.warning(
        "Request validation error",
        extra={"extra_fields": {"path": request.url.path, "error_count": len(formatted_errors)}},
    )
    return _build_error_response(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        error_code="VALIDATION_ERROR",
        message="Request validation failed.",
        details=formatted_errors,
    )


async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    """Handle SQLAlchemy integrity constraint violations safely."""
    logger.error(
        "Database integrity error",
        extra={"extra_fields": {"path": request.url.path, "error": str(exc.orig)}},
    )
    return _build_error_response(
        status_code=status.HTTP_409_CONFLICT,
        error_code="DATABASE_INTEGRITY_ERROR",
        message="The operation conflicts with an existing record or constraint.",
    )


async def sqlalchemy_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    """Handle database operational and general SQLAlchemy errors safely."""
    is_connection_error = isinstance(exc, OperationalError)
    logger.exception(
        "Database error",
        extra={"extra_fields": {"path": request.url.path, "connection_error": is_connection_error}},
    )
    if is_connection_error:
        return _build_error_response(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="DATABASE_CONNECTION_ERROR",
            message="Database service is temporarily unavailable.",
        )
    return _build_error_response(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        error_code="DATABASE_ERROR",
        message="A database error occurred while processing the request.",
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all handler for unexpected internal errors."""
    logger.exception(
        "Unhandled server exception",
        extra={"extra_fields": {"path": request.url.path, "exc_type": type(exc).__name__}},
    )
    return _build_error_response(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        error_code="INTERNAL_SERVER_ERROR",
        message="An unexpected internal error occurred.",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register all centralized exception handlers on the FastAPI app."""
    app.add_exception_handler(AppException, app_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(IntegrityError, integrity_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(SQLAlchemyError, sqlalchemy_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_exception_handler)
