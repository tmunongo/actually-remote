"""Re-normalize stored job payloads without requests or liveness changes."""

import json

import zstandard
from sqlalchemy import Engine, select, update

from remotefit.domain.jobs import RawJob
from remotefit.ingest.adapters import ADAPTERS
from remotefit.store.catalog import boards, posting_values
from remotefit.store.models import companies, job_raw, jobs


def reparse(engine: Engine, source: str) -> int:
    if source not in ADAPTERS:
        raise ValueError("Unsupported source")
    known_boards = {board.id: board for board in boards(engine, source, due_only=False)}
    count = 0
    with engine.connect() as conn:
        candidates = conn.execute(
            select(jobs.c.id, jobs.c.board_id)
            .join(companies)
            .where(
                jobs.c.source == source,
                jobs.c.suppressed_at.is_(None),
                companies.c.suppressed_at.is_(None),
            )
        ).all()
    for job, board_id in candidates:
        board = known_boards.get(board_id)
        if board is None:
            continue
        with engine.connect() as conn:
            payload = conn.execute(
                select(job_raw.c.payload_zstd)
                .where(job_raw.c.job_id == job)
                .order_by(job_raw.c.fetched_at.desc())
                .limit(1)
            ).scalar_one_or_none()
        if payload is None:
            continue
        raw = json.loads(zstandard.ZstdDecompressor().decompress(payload, max_output_size=33554432))
        record = ADAPTERS[source].normalize(RawJob(board=board, payload=raw))
        with engine.begin() as conn:
            values = posting_values(conn, board, record)
            if values is None:
                continue
            conn.execute(update(jobs).where(jobs.c.id == job).values(**values))
        count += 1
    from remotefit.services.assessment import reassess

    reassess(engine, source)
    return count
