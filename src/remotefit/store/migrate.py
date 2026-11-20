"""Packaged migration entry point, independent of the working directory."""

from pathlib import Path

from alembic import command
from alembic.config import Config


def migration_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    return config


def migrate() -> None:
    command.upgrade(migration_config(), "head")
