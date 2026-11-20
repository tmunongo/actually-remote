"""Public readiness checks only connectivity and expected schema, never catalog data."""

from alembic.script import ScriptDirectory
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from remotefit.store.migrate import migration_config


def expected_revision() -> str | None:
    return ScriptDirectory.from_config(migration_config()).get_current_head()


def ready(engine: Engine, expected: str | None) -> bool:
    try:
        with engine.connect() as conn:
            return (
                conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                == expected
            )
    except SQLAlchemyError:
        return False
