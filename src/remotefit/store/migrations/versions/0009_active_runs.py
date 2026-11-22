"""Prevent duplicate paid generation for the same application."""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "CREATE UNIQUE INDEX ux_document_runs_active ON document_runs(draft_id) WHERE status IN ('queued','running')"
    )


def downgrade():
    op.execute("DROP INDEX ux_document_runs_active")
