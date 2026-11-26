"""Cache manually requested career match ratings."""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE job_matches (
        user_id INTEGER NOT NULL,
        job_id INTEGER NOT NULL,
        fingerprint TEXT NOT NULL,
        result_json TEXT NOT NULL,
        computed_at TEXT NOT NULL,
        CONSTRAINT pk_job_matches PRIMARY KEY (user_id, job_id),
        CONSTRAINT fk_job_matches_user_id_users FOREIGN KEY(user_id)
            REFERENCES users (id) ON DELETE CASCADE,
        CONSTRAINT fk_job_matches_job_id_jobs FOREIGN KEY(job_id)
            REFERENCES jobs (id) ON DELETE CASCADE
    ) STRICT""")


def downgrade():
    op.execute("DROP TABLE job_matches")
