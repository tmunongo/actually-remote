"""Invalidate public search caches immediately on catalog changes."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None
TABLES = ("jobs", "companies", "job_scope", "job_scope_country", "job_scope_excluded")


def upgrade():
    op.execute("CREATE INDEX ix_audit_user_action_at ON audit_log(user_id,action,at)")
    op.execute(
        "CREATE TABLE catalog_revision(id INTEGER NOT NULL PRIMARY KEY CHECK(id=1), value INTEGER NOT NULL DEFAULT 0) STRICT"
    )
    op.execute("INSERT INTO catalog_revision(id,value) VALUES(1,0)")
    for table in TABLES:
        for event in ("INSERT", "UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER revision_{table}_{event.lower()} AFTER {event} ON {table} BEGIN UPDATE catalog_revision SET value=value+1 WHERE id=1; END"
            )


def downgrade():
    op.execute("DROP INDEX ix_audit_user_action_at")
    for table in TABLES:
        for event in ("insert", "update", "delete"):
            op.execute(f"DROP TRIGGER revision_{table}_{event}")
    op.execute("DROP TABLE catalog_revision")
