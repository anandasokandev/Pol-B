"""Pagination schemas and query parameter helpers."""

from pydantic import BaseModel, Field

from app.common.constants import DEFAULT_PAGE, DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.common.utils import calculate_total_pages


class PaginationParams(BaseModel):
    """Validated pagination parameters with bounded page size."""

    page: int = Field(default=DEFAULT_PAGE, ge=1, description="1-based page number")
    page_size: int = Field(
        default=DEFAULT_PAGE_SIZE,
        ge=1,
        le=MAX_PAGE_SIZE,
        description="Number of records per page",
    )

    @property
    def offset(self) -> int:
        """Calculate SQL offset from page and page_size."""
        return (self.page - 1) * self.page_size


class PaginatedResponse[T](BaseModel):
    """Standard paginated response envelope."""

    data: list[T]
    current_page: int
    page_size: int
    total_records: int
    total_pages: int

    @classmethod
    def create(
        cls,
        data: list[T],
        current_page: int,
        page_size: int,
        total_records: int,
    ) -> "PaginatedResponse[T]":
        """Construct a PaginatedResponse from query results and total count."""
        return cls(
            data=data,
            current_page=current_page,
            page_size=page_size,
            total_records=total_records,
            total_pages=calculate_total_pages(total_records, page_size),
        )
