"""Ingest-only catalog writes. Transactions never span a network operation."""

import csv
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import zstandard
from sqlalchemy import Connection, Engine, delete, insert, select, update
from sqlalchemy.dialects.sqlite import insert as upsert

from remotefit.domain.jobs import Board, JobRecord, RawJob
from remotefit.store.models import board_raw, companies, company_ats, fetch_runs, job_raw, jobs


def now() -> str:
    return datetime.now(UTC).isoformat()


def seed_companies(engine: Engine, path: Path) -> int:
    count = 0
    with path.open(newline="") as stream, engine.begin() as conn:
        for row in csv.DictReader(stream):
            statement = upsert(companies).values(
                name=row["name"],
                slug=row["slug"],
                website=row["website"],
                careers_url=row.get("careers_url") or None,
                discovered_via=row["discovered_via"],
                first_seen_at=now(),
            )
            conn.execute(statement.on_conflict_do_nothing(index_elements=["slug"]))
            company = conn.execute(
                select(companies.c.id).where(companies.c.slug == row["slug"])
            ).scalar_one()
            if row.get("ats") and row.get("board_token"):
                conn.execute(
                    upsert(company_ats)
                    .values(
                        company_id=company,
                        ats=row["ats"],
                        board_token=row["board_token"],
                        board_url=row.get("board_url"),
                        status="unverified",
                    )
                    .on_conflict_do_nothing(index_elements=["ats", "board_token"])
                )
            count += 1
    return count


def boards(engine: Engine, source: str | None = None, *, due_only: bool = True) -> list[Board]:
    query = (
        select(company_ats)
        .join(companies)
        .where(
            companies.c.suppressed_at.is_(None),
        )
    )
    if due_only:
        query = query.where((company_ats.c.retry_at.is_(None)) | (company_ats.c.retry_at <= now()))
    if source:
        query = query.where(company_ats.c.ats == source)
    with engine.connect() as conn:
        return [
            Board(
                id=row.id,
                company_id=row.company_id,
                ats=row.ats,
                token=row.board_token,
                etag=row.etag,
                last_modified=row.last_modified,
                snapshot_ids=json.loads(row.snapshot_ids_json)
                if row.snapshot_ids_json is not None
                else None,
            )
            for row in conn.execute(query)
        ]


def record_board_raw(engine: Engine, board: Board, payload: bytes) -> None:
    with engine.begin() as conn:
        conn.execute(
            insert(board_raw).values(
                board_id=board.id, fetched_at=now(), payload_zstd=zstandard.compress(payload)
            )
        )
        keep = (
            select(board_raw.c.id)
            .where(board_raw.c.board_id == board.id)
            .order_by(board_raw.c.id.desc())
            .limit(3)
        )
        conn.execute(
            delete(board_raw).where(board_raw.c.board_id == board.id, board_raw.c.id.not_in(keep))
        )


def begin_run(engine: Engine, source: str) -> int:
    with engine.begin() as conn:
        return conn.execute(
            insert(fetch_runs)
            .values(source=source, started_at=now(), status="running")
            .returning(fetch_runs.c.id)
        ).scalar_one()


def finish_run(engine: Engine, run_id: int, stats: dict, error: str | None = None) -> None:
    with engine.begin() as conn:
        conn.execute(
            update(fetch_runs)
            .where(fetch_runs.c.id == run_id)
            .values(
                finished_at=now(),
                status="failed" if error else "ok",
                stats_json=json.dumps(stats, sort_keys=True),
                error=error,
            )
        )


def latest_refresh(engine: Engine) -> dict:
    with engine.connect() as conn:
        run = (
            conn.execute(
                select(fetch_runs)
                .where(fetch_runs.c.source == "all")
                .order_by(fetch_runs.c.id.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
    if run is None:
        return {"state": "empty", "checked_at": "", "boards": 0, "errors": 0}
    stats = json.loads(run["stats_json"] or "{}")
    return {
        "state": run["status"],
        "checked_at": run["finished_at"] or run["started_at"] or "",
        "boards": stats.get("boards", 0),
        "errors": len(stats.get("errors", [])),
    }


def posting_values(conn: Connection, board: Board, record: JobRecord) -> dict | None:
    company_id = board.company_id
    if record.company_name:
        # Reuse known employers (including takedowns) without changing their board details.
        slug = f"{record.source}:{record.company_name.casefold()}"
        company = conn.execute(
            select(companies.c.id, companies.c.suppressed_at)
            .where(
                (companies.c.name.collate("NOCASE") == record.company_name)
                | (companies.c.slug == slug)
            )
            .order_by(companies.c.suppressed_at.is_not(None).desc(), companies.c.id)
            .limit(1)
        ).first()
        if company:
            if company.suppressed_at is not None:
                return None
            company_id = company.id
        else:
            company_id = conn.execute(
                insert(companies)
                .values(
                    name=record.company_name,
                    slug=slug,
                    discovered_via=record.url,
                    first_seen_at=now(),
                )
                .returning(companies.c.id)
            ).scalar_one()
    return record.model_dump() | {"company_id": company_id}


def apply_snapshot(
    engine: Engine,
    board: Board,
    parsed: list[tuple[RawJob, JobRecord]],
    etag: str | None,
    modified: str | None,
) -> dict[str, int]:
    stats = {"new": 0, "updated": 0, "seen": 0}
    instant = now()
    with engine.begin() as conn:
        company = conn.execute(
            select(companies.c.suppressed_at).where(companies.c.id == board.company_id)
        ).scalar_one()
        if company is not None:
            return stats
        for raw, record in parsed:
            existing = (
                conn.execute(
                    select(jobs, companies.c.suppressed_at.label("employer_suppressed_at"))
                    .join(companies)
                    .where(jobs.c.source == record.source, jobs.c.external_id == record.external_id)
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None and (
                existing["suppressed_at"] is not None
                or existing["employer_suppressed_at"] is not None
            ):
                continue
            values = posting_values(conn, board, record)
            if values is None:
                continue
            values |= {
                "board_id": board.id,
                "last_seen_at": instant,
                "closed_at": None,
                "missing_runs": 0,
            }
            if existing is None:
                job = conn.execute(
                    insert(jobs).values(**values, first_seen_at=instant).returning(jobs.c.id)
                ).scalar_one()
                stats["new"] += 1
            else:
                job = existing["id"]
                conn.execute(update(jobs).where(jobs.c.id == job).values(**values))
                stats["updated"] += int(existing["content_hash"] != record.content_hash)
            conn.execute(
                insert(job_raw).values(
                    job_id=job,
                    fetched_at=instant,
                    payload_zstd=zstandard.compress(
                        json.dumps(raw.payload, sort_keys=True).encode()
                    ),
                )
            )
            conn.exec_driver_sql(
                """DELETE FROM job_raw WHERE job_id = ? AND rowid NOT IN
                (SELECT rowid FROM job_raw WHERE job_id = ? ORDER BY fetched_at DESC, rowid DESC
                 LIMIT 3)""",
                (job, job),
            )
            stats["seen"] += 1
        conn.execute(
            update(company_ats)
            .where(company_ats.c.id == board.id)
            .values(
                status="active",
                retry_at=None,
                last_ok_at=instant,
                etag=etag,
                last_modified=modified,
                snapshot_ids_json=json.dumps([record.external_id for _, record in parsed]),
            )
        )
    return stats


def close_absent(engine: Engine, board_ids: list[int], threshold: int) -> int:
    """Only called after every requested board fetched, parsed and committed."""
    closed = 0
    with engine.begin() as conn:
        for board_id in board_ids:
            board = conn.execute(select(company_ats).where(company_ats.c.id == board_id)).one()
            ids = json.loads(board.snapshot_ids_json)
            eligible = (
                jobs.c.board_id == board_id,
                jobs.c.closed_at.is_(None),
                jobs.c.suppressed_at.is_(None),
                jobs.c.external_id.not_in(ids),
                jobs.c.company_id.in_(
                    select(companies.c.id).where(companies.c.suppressed_at.is_(None))
                ),
            )
            conn.execute(update(jobs).where(*eligible).values(missing_runs=jobs.c.missing_runs + 1))
            result = conn.execute(
                update(jobs)
                .where(*eligible, jobs.c.missing_runs >= threshold)
                .values(closed_at=now())
            )
            closed += result.rowcount
    return closed


def verify_unchanged(engine: Engine, board: Board) -> dict[str, int]:
    if board.snapshot_ids is None:
        raise ValueError("304 without a previously committed complete snapshot")
    with engine.begin() as conn:
        result = conn.execute(
            update(jobs)
            .where(
                jobs.c.board_id == board.id,
                jobs.c.external_id.in_(board.snapshot_ids),
                jobs.c.suppressed_at.is_(None),
                jobs.c.company_id.in_(
                    select(companies.c.id).where(companies.c.suppressed_at.is_(None))
                ),
            )
            .values(last_seen_at=now(), missing_runs=0)
        )
        conn.execute(
            update(company_ats).where(company_ats.c.id == board.id).values(last_ok_at=now())
        )
    return {"new": 0, "updated": 0, "seen": result.rowcount}


def defer_failed_board(engine: Engine, board: Board, status: int) -> None:
    """Cache denied/dead boards for a day without advancing job liveness."""
    if status not in {403, 404, 410}:
        return
    with engine.begin() as conn:
        conn.execute(
            update(company_ats)
            .where(company_ats.c.id == board.id)
            .values(retry_at=(datetime.now(UTC) + timedelta(hours=24)).isoformat())
        )
