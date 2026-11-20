import sqlite3

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from remotefit.store.database import build_engine
from remotefit.store.migrate import migration_config
from remotefit.store.models import metadata


def test_connection_settings(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path}/test.db")
    for _ in range(2):
        with engine.connect() as conn:
            for setting, expected in (
                ("journal_mode", "wal"),
                ("synchronous", 1),
                ("busy_timeout", 5000),
                ("foreign_keys", 1),
            ):
                assert conn.exec_driver_sql(f"PRAGMA {setting}").scalar_one() == expected
    engine.dispose()


def test_baseline_integrity_and_reversibility(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path}/migrated.db"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = migration_config()
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    engine = build_engine(database_url)
    with engine.connect() as conn:
        names = set(inspect(conn).get_table_names())
        assert set(metadata.tables) <= names
        for row in conn.exec_driver_sql("PRAGMA table_list").mappings():
            if row["name"] in metadata.tables:
                assert row["strict"] == 1
        conn.exec_driver_sql("INSERT INTO jobs_fts(rowid,title) VALUES (1, 'Engineer')")
        assert (
            conn.exec_driver_sql(
                "SELECT rowid FROM jobs_fts WHERE jobs_fts MATCH 'engineer'"
            ).scalar_one()
            == 1
        )
        conn.rollback()
        # FTS is deliberately raw SQL; exclude its shadow tables from ORM comparison.
        context = MigrationContext.configure(
            conn,
            opts={
                "include_object": lambda obj, name, kind, reflected, compare_to: (
                    not (kind == "table" and name.startswith("jobs_fts"))
                )
            },
        )
        assert compare_metadata(context, metadata) == []
    with engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO users(id,email,created_at) VALUES (1,'A@ex.org','now')")
        with pytest.raises(IntegrityError):
            conn.exec_driver_sql("INSERT INTO users(email,created_at) VALUES ('a@ex.org','now')")
        conn.exec_driver_sql("INSERT INTO profiles(user_id,updated_at) VALUES (1,'now')")
        with pytest.raises(IntegrityError):
            conn.exec_driver_sql("INSERT INTO profiles(user_id,updated_at) VALUES (99,'now')")
        conn.exec_driver_sql("DELETE FROM users WHERE id=1")
        assert conn.exec_driver_sql("SELECT count(*) FROM profiles").scalar_one() == 0
    engine.dispose()
    command.downgrade(config, "base")
    with sqlite3.connect(tmp_path / "migrated.db") as conn:
        remaining = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert not (set(metadata.tables) & remaining)
    command.upgrade(config, "head")
