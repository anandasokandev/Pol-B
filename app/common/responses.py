"""Consistent API response envelopes."""

from pydantic import BaseModel


class SuccessResponse[T](BaseModel):
    """Standard envelope for successful single-resource or action responses."""

    success: bool = True
    message: str = "Operation completed successfully."
    data: T


class MessageResponse(BaseModel):
    """Standard envelope for responses that only return a message."""

    success: bool = True
    message: str
