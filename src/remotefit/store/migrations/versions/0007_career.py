"""Local career bank and encrypted writing preferences."""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE career_profiles (
        user_id INTEGER NOT NULL PRIMARY KEY,
        revision INTEGER NOT NULL DEFAULT 0,
        data_json TEXT NOT NULL DEFAULT '{}',
        pending_json TEXT,
        sources_json TEXT NOT NULL DEFAULT '{}',
        CONSTRAINT fk_career_profiles_user_id_users FOREIGN KEY(user_id)
            REFERENCES users (id) ON DELETE CASCADE
    ) STRICT""")
    op.execute("""CREATE TABLE writing_settings (
        user_id INTEGER NOT NULL PRIMARY KEY,
        data_json TEXT NOT NULL DEFAULT '{}',
        key_ciphertext TEXT,
        CONSTRAINT fk_writing_settings_user_id_users FOREIGN KEY(user_id)
            REFERENCES users (id) ON DELETE CASCADE
    ) STRICT""")


def downgrade():
    op.execute("DROP TABLE writing_settings")
    op.execute("DROP TABLE career_profiles")
