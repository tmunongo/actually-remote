from sqlalchemy import Engine, select, update

from remotefit.domain.roles import classify_title
from remotefit.store.models import jobs


def reindex(engine: Engine) -> int:
    with engine.connect() as conn:
        rows = conn.execute(
            select(jobs.c.id, jobs.c.title, jobs.c.role_family, jobs.c.seniority)
        ).all()
    for start in range(0, len(rows), 250):
        with engine.begin() as conn:
            for row in rows[start : start + 250]:
                role, seniority = classify_title(row.title)
                conn.execute(
                    update(jobs)
                    .where(jobs.c.id == row.id)
                    .values(
                        role_family=row.role_family or role, seniority=row.seniority or seniority
                    )
                )
    with engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO jobs_fts(jobs_fts) VALUES('delete-all')")
        conn.exec_driver_sql("""INSERT INTO jobs_fts(rowid,title,company_name,description_text,tags)
            SELECT j.id,j.title,c.name,coalesce(j.description_text,''),coalesce(j.tags_json,'')
            FROM jobs j JOIN companies c ON c.id=j.company_id""")
    return len(rows)
