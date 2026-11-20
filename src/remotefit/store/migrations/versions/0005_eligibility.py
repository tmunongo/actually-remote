"""Represent approximate overlap without claiming an exact timezone interval."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("job_scope", "company_scope"):
        op.add_column(
            name,
            sa.Column("timezone_approximate", sa.Integer(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    for name in ("job_scope", "company_scope"):
        op.drop_column(name, "timezone_approximate")
