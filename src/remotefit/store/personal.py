"""Every personal repository operation is constrained by the requesting user_id."""

import json
from typing import Any

from sqlalchemy import Engine, delete, func, insert, select, update

from remotefit.store.clock import instant
from remotefit.store.models import (
    application_drafts,
    applications,
    audit_log,
    career_profiles,
    gold_jobs,
    job_matches,
    login_tokens,
    oauth_identities,
    profiles,
    saved_searches,
    sessions,
    user_job_state,
    users,
    writing_settings,
)


class PersonalStore:
    def __init__(self, engine: Engine):
        self.engine = engine

    def profile(self, user_id: int) -> dict[str, Any]:
        with self.engine.connect() as conn:
            row = (
                conn.execute(select(profiles).where(profiles.c.user_id == user_id)).mappings().one()
            )
            return dict(row)

    def save_profile(self, user_id: int, values: dict[str, Any]) -> None:
        allowed = set(profiles.c.keys()) - {"user_id", "updated_at"}
        if not set(values) <= allowed:
            raise ValueError("Unexpected profile fields")
        with self.engine.begin() as conn:
            conn.execute(
                update(profiles)
                .where(profiles.c.user_id == user_id)
                .values(**values, updated_at=instant())
            )

    def export(self, user_id: int) -> dict[str, Any]:
        with self.engine.begin() as conn:
            result: dict[str, Any] = {
                "user": dict(
                    conn.execute(select(users).where(users.c.id == user_id)).mappings().one()
                )
            }
            for table in (
                profiles,
                career_profiles,
                job_matches,
                sessions,
                oauth_identities,
                user_job_state,
                applications,
                application_drafts,
                saved_searches,
                audit_log,
            ):
                result[table.name] = [
                    dict(row)
                    for row in conn.execute(
                        select(table).where(table.c.user_id == user_id)
                    ).mappings()
                ]
            from remotefit.store.models import document_revisions, document_runs

            owned_drafts = select(application_drafts.c.id).where(
                application_drafts.c.user_id == user_id
            )
            for dependent in (document_revisions, document_runs):
                result[dependent.name] = [
                    dict(row)
                    for row in conn.execute(
                        select(dependent).where(dependent.c.draft_id.in_(owned_drafts))
                    ).mappings()
                ]
            result["writing_settings"] = [
                dict(row)
                for row in conn.execute(
                    select(writing_settings.c.user_id, writing_settings.c.data_json).where(
                        writing_settings.c.user_id == user_id
                    )
                ).mappings()
            ]
            result["login_tokens"] = [
                dict(row)
                for row in conn.execute(
                    select(login_tokens).where(login_tokens.c.email == result["user"]["email"])
                ).mappings()
            ]
            result["gold_labels"] = [
                dict(row)
                for row in conn.execute(
                    select(gold_jobs).where(gold_jobs.c.labeled_by == user_id)
                ).mappings()
            ]
            conn.execute(
                insert(audit_log).values(user_id=user_id, action="profile_exported", at=instant())
            )
            return result

    def delete_account(self, user_id: int) -> None:
        with self.engine.begin() as conn:
            email = conn.execute(select(users.c.email).where(users.c.id == user_id)).scalar_one()
            conn.execute(delete(login_tokens).where(login_tokens.c.email == email))
            conn.execute(delete(audit_log).where(audit_log.c.user_id == user_id))
            conn.execute(delete(users).where(users.c.id == user_id))
            # Deliberately anonymous event: no surviving user id/email in metadata.
            conn.execute(
                insert(audit_log).values(
                    action="account_deleted", at=instant(), meta_json=json.dumps({"deleted": True})
                )
            )

    def set_state(self, user_id: int, job_id: int, status: str, note: str | None = None) -> bool:
        from sqlalchemy.dialects.sqlite import insert as upsert

        from remotefit.store.models import companies, jobs

        if status not in {"", "saved", "applied", "hidden"} or (
            note is not None and len(note) > 4000
        ):
            raise ValueError("Invalid job state or note")
        with self.engine.begin() as conn:
            exists = conn.execute(
                select(jobs.c.id)
                .join(companies)
                .where(
                    jobs.c.id == job_id,
                    jobs.c.closed_at.is_(None),
                    jobs.c.suppressed_at.is_(None),
                    companies.c.suppressed_at.is_(None),
                )
            ).scalar_one_or_none()
            if exists is None:
                return False
            if not status:
                conn.execute(
                    delete(user_job_state).where(
                        user_job_state.c.user_id == user_id, user_job_state.c.job_id == job_id
                    )
                )
                return True
            changes: dict[str, Any] = {"status": status, "updated_at": instant()}
            if note is not None:
                changes["note"] = note
            conn.execute(
                upsert(user_job_state)
                .values(
                    user_id=user_id, job_id=job_id, status=status, note=note, updated_at=instant()
                )
                .on_conflict_do_update(index_elements=["user_id", "job_id"], set_=changes)
            )
            if status == "applied":
                conn.execute(
                    update(application_drafts)
                    .where(
                        application_drafts.c.user_id == user_id,
                        application_drafts.c.job_id == job_id,
                    )
                    .values(status="applied", updated_at=instant())
                )
                prior = conn.execute(
                    select(applications.c.id)
                    .where(applications.c.user_id == user_id, applications.c.job_id == job_id)
                    .limit(1)
                ).scalar_one_or_none()
                if prior is None:
                    conn.execute(
                        insert(applications).values(
                            user_id=user_id, job_id=job_id, applied_at=instant()
                        )
                    )
        return True

    def searches(self, user_id: int) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            return [
                dict(row)
                for row in conn.execute(
                    select(saved_searches)
                    .where(saved_searches.c.user_id == user_id)
                    .order_by(saved_searches.c.id.desc())
                ).mappings()
            ]

    def save_search(self, user_id: int, name: str, query_string: str) -> int:
        if not name.strip() or len(name) > 80 or len(query_string) > 4096:
            raise ValueError("Name must be 1–80 characters and query at most 4096")
        with self.engine.begin() as conn:
            count = conn.execute(
                select(func.count())
                .select_from(saved_searches)
                .where(saved_searches.c.user_id == user_id)
            ).scalar_one()
            if count >= 50:
                raise ValueError("You can keep up to 50 saved searches")
            return conn.execute(
                insert(saved_searches)
                .values(
                    user_id=user_id,
                    name=name.strip(),
                    query_string=query_string,
                    created_at=instant(),
                )
                .returning(saved_searches.c.id)
            ).scalar_one()

    def get_search(self, user_id: int, search_id: int) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = (
                conn.execute(
                    select(saved_searches).where(
                        saved_searches.c.user_id == user_id, saved_searches.c.id == search_id
                    )
                )
                .mappings()
                .one_or_none()
            )
            return dict(row) if row else None

    def delete_search(self, user_id: int, search_id: int) -> bool:
        with self.engine.begin() as conn:
            result = conn.execute(
                delete(saved_searches).where(
                    saved_searches.c.user_id == user_id, saved_searches.c.id == search_id
                )
            )
            return result.rowcount == 1
