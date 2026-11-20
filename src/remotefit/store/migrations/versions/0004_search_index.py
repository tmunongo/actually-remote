"""FTS5 backfill and exact-old-value maintenance, including company rename."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("INSERT INTO jobs_fts(jobs_fts) VALUES('delete-all')")
    op.execute("""INSERT INTO jobs_fts(rowid,title,company_name,description_text,tags)
        SELECT j.id,j.title,c.name,coalesce(j.description_text,''),coalesce(j.tags_json,'')
        FROM jobs j JOIN companies c ON c.id=j.company_id""")
    op.execute("""CREATE TRIGGER jobs_fts_insert AFTER INSERT ON jobs BEGIN
        INSERT INTO jobs_fts(rowid,title,company_name,description_text,tags)
        VALUES(new.id,new.title,(SELECT name FROM companies WHERE id=new.company_id),
               coalesce(new.description_text,''),coalesce(new.tags_json,'')); END""")
    op.execute("""CREATE TRIGGER jobs_fts_delete AFTER DELETE ON jobs BEGIN
        INSERT INTO jobs_fts(jobs_fts,rowid,title,company_name,description_text,tags)
        VALUES('delete',old.id,old.title,(SELECT name FROM companies WHERE id=old.company_id),
               coalesce(old.description_text,''),coalesce(old.tags_json,'')); END""")
    op.execute("""CREATE TRIGGER jobs_fts_update AFTER UPDATE OF title,description_text,tags_json,company_id
        ON jobs WHEN old.title IS NOT new.title OR old.description_text IS NOT new.description_text
        OR old.tags_json IS NOT new.tags_json OR old.company_id IS NOT new.company_id BEGIN
        INSERT INTO jobs_fts(jobs_fts,rowid,title,company_name,description_text,tags)
        VALUES('delete',old.id,old.title,(SELECT name FROM companies WHERE id=old.company_id),
               coalesce(old.description_text,''),coalesce(old.tags_json,''));
        INSERT INTO jobs_fts(rowid,title,company_name,description_text,tags)
        VALUES(new.id,new.title,(SELECT name FROM companies WHERE id=new.company_id),
               coalesce(new.description_text,''),coalesce(new.tags_json,'')); END""")
    op.execute("""CREATE TRIGGER companies_fts_rename AFTER UPDATE OF name ON companies
        WHEN old.name IS NOT new.name BEGIN
        INSERT INTO jobs_fts(jobs_fts,rowid,title,company_name,description_text,tags)
        SELECT 'delete',j.id,j.title,old.name,coalesce(j.description_text,''),coalesce(j.tags_json,'')
        FROM jobs j WHERE j.company_id=new.id;
        INSERT INTO jobs_fts(rowid,title,company_name,description_text,tags)
        SELECT j.id,j.title,new.name,coalesce(j.description_text,''),coalesce(j.tags_json,'')
        FROM jobs j WHERE j.company_id=new.id; END""")
    op.execute("CREATE INDEX ix_jobs_browse ON jobs(workplace_type,closed_at,suppressed_at,id)")
    op.execute("CREATE INDEX ix_applications_user_job ON applications(user_id,job_id)")


def downgrade() -> None:
    for name in ("companies_fts_rename", "jobs_fts_update", "jobs_fts_delete", "jobs_fts_insert"):
        op.execute(f"DROP TRIGGER {name}")
    op.execute("DROP INDEX ix_jobs_browse")
    op.execute("DROP INDEX ix_applications_user_job")
    op.execute("INSERT INTO jobs_fts(jobs_fts) VALUES('delete-all')")
