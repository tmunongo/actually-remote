"""Negative-result cache for unavailable public board endpoints."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE company_ats ADD COLUMN retry_at TEXT")


def downgrade() -> None:
    op.execute("ALTER TABLE company_ats DROP COLUMN retry_at")
