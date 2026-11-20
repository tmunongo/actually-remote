"""Adapters parse complete ATS snapshots; normalization is pure and fixture-testable."""

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any, Protocol

from remotefit.domain.jobs import Board, JobRecord, RawJob
from remotefit.domain.roles import classify_title
from remotefit.ingest.sanitize import public_link, sanitize


class SourceAdapter(Protocol):
    def endpoint(self, board: Board) -> str: ...
    def list_jobs(self, board: Board, payload: Any) -> list[RawJob]: ...
    def normalize(self, raw: RawJob) -> JobRecord: ...


def token(board: Board) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", board.token):
        raise ValueError("Invalid ATS board token")
    return board.token


def records(board: Board, rows: Any) -> list[RawJob]:
    if not isinstance(rows, list):
        raise ValueError("Expected a complete jobs array")
    result = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), (str, int)):
            raise ValueError("Invalid job record or missing id; snapshot is incomplete")
        identity = str(row["id"])
        if not identity or identity in seen:
            raise ValueError("Empty or duplicate posting id; snapshot is incomplete")
        seen.add(identity)
        result.append(RawJob(board=board, payload=row))
    return result


def timestamp(value: str | int | float | None) -> str | None:
    if value is None:
        return None
    dt = (
        datetime.fromtimestamp(value / 1000, UTC)
        if isinstance(value, (int, float))
        else datetime.fromisoformat(value.replace("Z", "+00:00"))
    )
    if dt.tzinfo is None:
        raise ValueError("Source timestamp lacks a timezone")
    return dt.astimezone(UTC).isoformat()


def normalized(
    raw: RawJob, *, title: str, url: str, markup: str, apply_url: str | None = None, **fields: Any
) -> JobRecord:
    safe, plain = sanitize(markup)
    role, seniority = classify_title(title)
    payload_hash = hashlib.sha256(
        json.dumps(raw.payload, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    return JobRecord(
        source=raw.board.ats,
        external_id=f"{raw.board.token}:{raw.payload['id']}",
        title=title.strip(),
        role_family=role,
        seniority=seniority,
        url=public_link(url),
        apply_url=public_link(apply_url or url),
        description_html_safe=safe,
        description_text=plain,
        content_hash=payload_hash,
        **fields,
    )


def workplace(value: str | None) -> str:
    value = (value or "").lower().replace("-", "")
    return {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite"}.get(value, "unknown")
