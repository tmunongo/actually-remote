"""Administrative catalog operations enforce the role again at the data boundary."""

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, exists, func, select, update

from remotefit.store.models import (
    audit_log,
    companies,
    company_ats,
    fetch_runs,
    jobs,
    metadata,
    users,
)


def require_admin(conn, user_id: int) -> None:
    if (
        conn.execute(
            select(users.c.id).where(
                users.c.id == user_id, users.c.is_admin == 1, users.c.status == "active"
            )
        ).scalar_one_or_none()
        is None
    ):
        raise PermissionError("Administrator access required")


class AdminStore:
    def __init__(self, engine: Engine):
        self.engine = engine

    def suppress(self, user_id: int, subject: str, subject_id: int, reason: str) -> bool:
        if subject not in {"job", "company"} or not 1 <= len(reason.strip()) <= 500:
            raise ValueError("Choose job/company and a reason of 1–500 characters")
        table = jobs if subject == "job" else companies
        now = datetime.now(UTC).isoformat()
        values = {"suppressed_at": now}
        if subject == "company":
            values["suppression_reason"] = reason.strip()
        with self.engine.begin() as conn:
            require_admin(conn, user_id)
            result = conn.execute(update(table).where(table.c.id == subject_id).values(**values))
            if result.rowcount:
                conn.execute(
                    audit_log.insert().values(
                        user_id=user_id,
                        action="catalog_suppressed",
                        at=now,
                        meta_json=json.dumps(
                            {"subject": subject, "subject_id": subject_id, "reason": reason.strip()}
                        ),
                    )
                )
            return result.rowcount > 0

    def health(self, user_id: int) -> dict:
        scope = metadata.tables["job_scope"]
        cutoff = (datetime.now(UTC) - timedelta(hours=24)).isoformat()
        active = [
            jobs.c.closed_at.is_(None),
            jobs.c.suppressed_at.is_(None),
            companies.c.suppressed_at.is_(None),
        ]
        with self.engine.connect() as conn:
            require_admin(conn, user_id)
            boards = [
                dict(r)
                for r in conn.execute(
                    select(
                        company_ats.c.ats,
                        company_ats.c.board_token,
                        company_ats.c.status,
                        company_ats.c.last_ok_at,
                        company_ats.c.retry_at,
                        companies.c.name,
                    )
                    .join(companies)
                    .where(companies.c.suppressed_at.is_(None))
                    .order_by(company_ats.c.ats, companies.c.name)
                ).mappings()
            ]
            recent = [
                dict(r)
                for r in conn.execute(
                    select(fetch_runs).order_by(fetch_runs.c.id.desc()).limit(30)
                ).mappings()
            ]
            total = conn.execute(
                select(func.count()).select_from(jobs.join(companies)).where(*active)
            ).scalar_one()
            no_evidence = conn.execute(
                select(func.count())
                .select_from(jobs.join(companies).outerjoin(scope, scope.c.job_id == jobs.c.id))
                .where(*active, func.coalesce(scope.c.explicit, 0) == 0, scope.c.p_intl.is_(None))
            ).scalar_one()
            missing_ats = conn.execute(
                select(func.count())
                .select_from(companies)
                .where(
                    companies.c.suppressed_at.is_(None),
                    ~exists(select(1).where(company_ats.c.company_id == companies.c.id)),
                )
            ).scalar_one()
            all_companies = conn.execute(
                select(func.count())
                .select_from(companies)
                .where(companies.c.suppressed_at.is_(None))
            ).scalar_one()
            failures = conn.execute(
                select(func.count())
                .select_from(fetch_runs)
                .where(fetch_runs.c.started_at >= cutoff, fetch_runs.c.status == "failed")
            ).scalar_one()
            runs = conn.execute(
                select(func.count())
                .select_from(fetch_runs)
                .where(fetch_runs.c.started_at >= cutoff)
            ).scalar_one()
        return dict(
            boards=boards,
            runs=recent,
            open_jobs=total,
            no_evidence=no_evidence,
            no_evidence_percent=round(100 * no_evidence / total, 1) if total else 0,
            companies_without_ats=missing_ats,
            companies_without_ats_percent=round(100 * missing_ats / all_companies, 1)
            if all_companies
            else 0,
            failures_24h=failures,
            runs_24h=runs,
            stale_boards=sum(not b["last_ok_at"] or b["last_ok_at"] < cutoff for b in boards),
        )
