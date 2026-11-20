"""Every personal repository operation is constrained by the requesting user_id."""

import json
from typing import Any

from sqlalchemy import Engine, delete, insert, select, update

from remotefit.store.clock import instant
from remotefit.store.models import (
    applications,
    audit_log,
    gold_jobs,
    login_tokens,
    oauth_identities,
    profiles,
    saved_searches,
    sessions,
    user_job_state,
    users,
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
                sessions,
                oauth_identities,
                user_job_state,
                applications,
                saved_searches,
                audit_log,
            ):
                result[table.name] = [
                    dict(row)
                    for row in conn.execute(
                        select(table).where(table.c.user_id == user_id)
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
