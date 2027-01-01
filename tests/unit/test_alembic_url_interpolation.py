"""Regression tests for Alembic ConfigParser URL interpolation."""

from configparser import ConfigParser


def test_database_url_percent_encoding_survives_configparser_interpolation() -> None:
    """A URL-encoded password remains unchanged after ConfigParser reads it."""
    database_url = "postgresql+asyncpg://user:p%40ss%25word@localhost:5432/test_db"
    config = ConfigParser()
    config.add_section("alembic")

    config.set("alembic", "sqlalchemy.url", database_url.replace("%", "%%"))

    assert config.get("alembic", "sqlalchemy.url") == database_url


def test_database_url_without_percent_encoding_is_unchanged() -> None:
    """A normal database URL is not changed by the escaping step."""
    database_url = "postgresql+asyncpg://user:password@localhost:5432/test_db"
    config = ConfigParser()
    config.add_section("alembic")

    config.set("alembic", "sqlalchemy.url", database_url.replace("%", "%%"))

    assert config.get("alembic", "sqlalchemy.url") == database_url
