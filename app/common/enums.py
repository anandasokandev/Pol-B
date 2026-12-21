"""Shared enumerations."""

from enum import StrEnum


class SortOrder(StrEnum):
    """Supported sorting directions."""

    ASC = "asc"
    DESC = "desc"


class SystemRole(StrEnum):
    """Built-in system role names."""

    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    USER = "user"
