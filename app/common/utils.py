"""Shared pure utility functions."""

import math
from datetime import UTC, datetime


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(UTC)


def calculate_total_pages(total_records: int, page_size: int) -> int:
    """Compute total number of pages for a given record count and page size."""
    if total_records <= 0 or page_size <= 0:
        return 0
    return math.ceil(total_records / page_size)
