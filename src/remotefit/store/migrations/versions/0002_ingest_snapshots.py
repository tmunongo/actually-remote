"""Board ownership, absence counters and validated conditional-fetch state."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE company_ats ADD COLUMN etag TEXT")
    op.execute("ALTER TABLE company_ats ADD COLUMN last_modified TEXT")
    op.execute("ALTER TABLE company_ats ADD COLUMN snapshot_ids_json TEXT")
    op.execute("ALTER TABLE jobs ADD COLUMN board_id INTEGER REFERENCES company_ats(id)")
    op.execute("ALTER TABLE jobs ADD COLUMN missing_runs INTEGER NOT NULL DEFAULT 0")
    op.execute("""CREATE TABLE board_raw (
        id INTEGER NOT NULL PRIMARY KEY,
        board_id INTEGER NOT NULL REFERENCES company_ats(id),
        fetched_at TEXT NOT NULL,
        payload_zstd BLOB NOT NULL
    ) STRICT""")


def downgrade() -> None:
    op.execute("DROP TABLE board_raw")
    op.execute("ALTER TABLE jobs DROP COLUMN missing_runs")
    op.execute("ALTER TABLE jobs DROP COLUMN board_id")
    op.execute("ALTER TABLE company_ats DROP COLUMN snapshot_ids_json")
    op.execute("ALTER TABLE company_ats DROP COLUMN last_modified")
    op.execute("ALTER TABLE company_ats DROP COLUMN etag")
