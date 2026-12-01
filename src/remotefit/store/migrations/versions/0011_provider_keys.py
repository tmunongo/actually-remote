"""Keep credentials separate for each writing provider."""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE writing_settings ADD COLUMN groq_key_ciphertext TEXT")
    op.execute("ALTER TABLE writing_settings ADD COLUMN lm_studio_key_ciphertext TEXT")


def downgrade():
    op.execute("ALTER TABLE writing_settings DROP COLUMN lm_studio_key_ciphertext")
    op.execute("ALTER TABLE writing_settings DROP COLUMN groq_key_ciphertext")
