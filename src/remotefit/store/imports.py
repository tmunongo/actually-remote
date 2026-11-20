"""Recognized board registration; user attribution is required for imports."""

import json
from datetime import UTC, datetime

from sqlalchemy import Engine, select
from sqlalchemy.dialects.sqlite import insert

from remotefit.domain.jobs import Board
from remotefit.store.models import audit_log, companies, company_ats


def ensure_board(engine: Engine, user_id: int, ats: str, token: str) -> Board:
    now = datetime.now(UTC).isoformat()
    with engine.begin() as conn:
        existing = (
            conn.execute(
                select(company_ats).where(
                    company_ats.c.ats == ats, company_ats.c.board_token == token
                )
            )
            .mappings()
            .first()
        )
        if existing is None:
            slug = f"{ats}-{token.lower()}"
            conn.execute(
                insert(companies)
                .values(
                    name=token, slug=slug, discovered_via="manual_ats_import", first_seen_at=now
                )
                .on_conflict_do_nothing(index_elements=["slug"])
            )
            company_id = conn.execute(
                select(companies.c.id).where(companies.c.slug == slug)
            ).scalar_one()
            conn.execute(
                insert(company_ats)
                .values(company_id=company_id, ats=ats, board_token=token, status="unverified")
                .on_conflict_do_nothing(index_elements=["ats", "board_token"])
            )
            existing = (
                conn.execute(
                    select(company_ats).where(
                        company_ats.c.ats == ats, company_ats.c.board_token == token
                    )
                )
                .mappings()
                .one()
            )
        if (
            conn.execute(
                select(companies.c.suppressed_at).where(companies.c.id == existing["company_id"])
            ).scalar_one()
            is not None
        ):
            raise ValueError("This board is unavailable")
        conn.execute(
            audit_log.insert().values(
                user_id=user_id,
                action="ats_import_requested",
                at=now,
                meta_json=json.dumps({"source": ats, "board_id": existing["id"]}),
            )
        )
        return Board.model_validate(
            {"id": existing["id"], "company_id": existing["company_id"], "ats": ats, "token": token}
        )


def reserve_import(engine: Engine, user_id: int) -> bool:
    """Atomic rolling-24h quota; persists across restarts and concurrent workers."""
    from datetime import timedelta

    from sqlalchemy import func, literal

    from remotefit.store.models import users

    now = datetime.now(UTC)
    attempts = (
        select(func.count())
        .select_from(audit_log)
        .where(
            audit_log.c.user_id == user_id,
            audit_log.c.action == "ats_import_attempt",
            audit_log.c.at >= (now - timedelta(days=1)).isoformat(),
        )
        .scalar_subquery()
    )
    statement = (
        audit_log.insert()
        .from_select(
            ["user_id", "action", "at"],
            select(users.c.id, literal("ats_import_attempt"), literal(now.isoformat())).where(
                users.c.id == user_id, users.c.status == "active", attempts < 10
            ),
        )
        .returning(audit_log.c.id)
    )
    with engine.begin() as conn:
        return conn.execute(statement).scalar_one_or_none() is not None
