"""Reprocessable, viewer-independent assessment use case; no outbound requests."""

import json

import zstandard
from sqlalchemy import Engine, select

from remotefit.domain.extraction import extract
from remotefit.domain.structured import location_fields
from remotefit.services.eligibility_config import load_gazetteer, load_policy
from remotefit.store.assessments import save
from remotefit.store.models import companies, job_raw, jobs, metadata


def reassess(
    engine: Engine, source: str | None = None, *, board_id: int | None = None
) -> dict[str, int]:
    policy, gazetteer = load_policy(), load_gazetteer()
    company_scope = metadata.tables["company_scope"]
    statement = (
        select(jobs, company_scope.c.p_intl.label("company_prior"))
        .select_from(jobs.join(companies))
        .outerjoin(company_scope, company_scope.c.company_id == companies.c.id)
        .where(jobs.c.suppressed_at.is_(None), companies.c.suppressed_at.is_(None))
    )
    if board_id is not None:
        statement = statement.where(jobs.c.board_id == board_id)
    if source:
        statement = statement.where(jobs.c.source == source)
    with engine.connect() as conn:
        rows = [dict(r) for r in conn.execute(statement).mappings()]
    changed = 0
    for row in rows:
        with engine.connect() as conn:
            payload = conn.execute(
                select(job_raw.c.payload_zstd)
                .where(job_raw.c.job_id == row["id"])
                .order_by(job_raw.c.fetched_at.desc())
                .limit(1)
            ).scalar_one_or_none()
        if payload is not None:
            raw = json.loads(
                zstandard.ZstdDecompressor().decompress(payload, max_output_size=33554432)
            )
            row["location_fields"] = location_fields(row["source"], raw)
        result = extract(row, gazetteer, policy, row["company_prior"])
        changed += save(engine, row["id"], result)
    return {"assessed": len(rows), "changed": changed, "unchanged": len(rows) - changed}
