"""Application snapshots, optimistic document revisions and recoverable runs."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE application_drafts (
        id INTEGER NOT NULL PRIMARY KEY,
        user_id INTEGER NOT NULL,
        job_id INTEGER,
        company TEXT NOT NULL,
        title TEXT NOT NULL,
        job_snapshot_json TEXT NOT NULL,
        career_snapshot_json TEXT NOT NULL,
        current_revision INTEGER NOT NULL DEFAULT 1,
        sequence INTEGER NOT NULL DEFAULT 1,
        status TEXT NOT NULL DEFAULT 'draft',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        CONSTRAINT fk_application_drafts_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
        CONSTRAINT fk_application_drafts_job_id_jobs FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE SET NULL
    ) STRICT""")
    op.execute("""CREATE TABLE document_revisions (
        draft_id INTEGER NOT NULL,
        number INTEGER NOT NULL,
        resume_md TEXT NOT NULL,
        cover_md TEXT NOT NULL,
        paper TEXT NOT NULL,
        sources_json TEXT NOT NULL DEFAULT '[]',
        kind TEXT NOT NULL DEFAULT 'edit',
        created_at TEXT NOT NULL,
        PRIMARY KEY(draft_id, number),
        CONSTRAINT fk_document_revisions_draft_id_application_drafts FOREIGN KEY(draft_id) REFERENCES application_drafts (id) ON DELETE CASCADE
    ) STRICT""")
    op.execute("""CREATE TABLE document_runs (
        id INTEGER NOT NULL PRIMARY KEY,
        draft_id INTEGER NOT NULL,
        mode TEXT NOT NULL,
        status TEXT NOT NULL,
        input_revision INTEGER NOT NULL,
        snapshot_json TEXT NOT NULL,
        candidate_revision INTEGER,
        message TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        CONSTRAINT fk_document_runs_draft_id_application_drafts FOREIGN KEY(draft_id) REFERENCES application_drafts (id) ON DELETE CASCADE
    ) STRICT""")
    op.execute(
        "CREATE INDEX ix_application_drafts_user_updated ON application_drafts(user_id,updated_at)"
    )


def downgrade():
    op.execute("DROP TABLE document_runs")
    op.execute("DROP TABLE document_revisions")
    op.execute("DROP TABLE application_drafts")
