"""Fetch complete board snapshots, store raw data, normalize, then reconcile.

No job is closed until every requested board has succeeded. This deliberately
sacrifices closure freshness when a source is unavailable rather than risk
marking live jobs closed during a partial or interrupted run.
"""

import asyncio
import json
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import Engine
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

from remotefit.domain.jobs import Board, JobRecord, RawJob
from remotefit.ingest.adapters import ADAPTERS
from remotefit.ingest.adapters.hn import fetch_thread
from remotefit.ops.writer import exclusive_catalog
from remotefit.store import catalog

MAX_BYTES = 32 * 1024 * 1024


@dataclass
class Snapshot:
    board: Board
    parsed: list[tuple[RawJob, JobRecord]] | None
    etag: str | None = None
    modified: str | None = None


class TemporaryFailure(Exception):
    pass


class Fetcher:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.limits: dict[str, asyncio.Semaphore] = defaultdict(lambda: asyncio.Semaphore(2))

    async def fetch(
        self, board: Board, *, force: bool = False
    ) -> tuple[bytes | None, dict[str, str]]:
        url = ADAPTERS[board.ats].endpoint(board)
        if board.ats == "hn":
            # A thread or profile validator says nothing about edits to its comments.
            size = 0

            async def get_json(item_url: str) -> Any:
                nonlocal size
                body, _ = await self._request(item_url)
                assert body is not None
                size += len(body)
                if size > MAX_BYTES:
                    raise ValueError("Hacker News thread exceeds the snapshot size cap")
                return json.loads(body)

            comments = await fetch_thread(url, get_json)
            return json.dumps(comments).encode(), {}
        headers = None
        if not force and board.snapshot_ids is not None:
            headers = {}
            if board.etag:
                headers["If-None-Match"] = board.etag
            if board.last_modified:
                headers["If-Modified-Since"] = board.last_modified
        return await self._request(url, headers)

    async def _request(
        self, url: str, headers: dict[str, str] | None = None
    ) -> tuple[bytes | None, dict[str, str]]:
        host = httpx.URL(url).host
        async with self.limits[host]:
            async with asyncio.timeout(60):
                async for attempt in AsyncRetrying(
                    stop=stop_after_attempt(3),
                    wait=wait_random_exponential(multiplier=1, max=8),
                    retry=retry_if_exception_type((httpx.TransportError, TemporaryFailure)),
                    reraise=True,
                ):
                    with attempt:
                        async with self.client.stream(
                            "GET", url, headers=headers, follow_redirects=False
                        ) as response:
                            if response.status_code == 304:
                                if headers is None:
                                    raise ValueError("Unexpected 304 without a complete snapshot")
                                return None, dict(response.headers)
                            if response.status_code == 429:
                                # A retry-after longer than this run's budget is
                                # a failure, not permission to retry too early.
                                delay = response.headers.get("Retry-After", "1")
                                if not delay.isdigit() or int(delay) > 15:
                                    raise ValueError(
                                        "Rate limited; defer this board to a later run"
                                    )
                                await asyncio.sleep(int(delay))
                                raise TemporaryFailure("Rate limited")
                            if response.status_code >= 500:
                                raise TemporaryFailure("Source unavailable")
                            response.raise_for_status()
                            if (
                                not response.headers.get("content-type", "")
                                .split(";")[0]
                                .endswith(("/json", "+json"))
                            ):
                                raise ValueError("Expected JSON content type")
                            chunks = bytearray()
                            async for chunk in response.aiter_bytes():
                                if len(chunks) + len(chunk) > MAX_BYTES:
                                    raise ValueError("ATS snapshot exceeds the response size cap")
                                chunks.extend(chunk)
                            return bytes(chunks), dict(response.headers)
        raise RuntimeError("Retry loop produced no response")


@exclusive_catalog
async def ingest(
    engine: Engine,
    *,
    source: str | None = None,
    force: bool = False,
    missing_threshold: int = 2,
    user_agent: str = "ActuallyRemote/0.1 (+http://localhost:8000/contact; development)",
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    if missing_threshold < 2:
        raise ValueError("Require at least two successful absences before closure")
    run_id = catalog.begin_run(engine, source or "all")
    stats: dict[str, Any] = {
        "boards": 0,
        "new": 0,
        "updated": 0,
        "seen": 0,
        "closed": 0,
        "errors": [],
    }
    owned = client is None
    client = client or httpx.AsyncClient(timeout=30, headers={"User-Agent": user_agent})
    fetcher = Fetcher(client)
    completed = False
    try:
        requested = catalog.boards(engine, source, due_only=not force)

        async def fetch_one(board: Board) -> Snapshot | None:
            try:
                payload, headers = await fetcher.fetch(board, force=force)
                if payload is None:
                    return Snapshot(board, None)
                catalog.record_board_raw(engine, board, payload)
                adapter = ADAPTERS[board.ats]
                raw = adapter.list_jobs(board, json.loads(payload))
                parsed = [(r, adapter.normalize(r)) for r in raw]
                return Snapshot(board, parsed, headers.get("etag"), headers.get("last-modified"))
            except Exception as exc:
                if isinstance(exc, httpx.HTTPStatusError):
                    catalog.defer_failed_board(engine, board, exc.response.status_code)
                # Never log source body, candidate data, tokens or raw URLs.
                stats["errors"].append(
                    {"board_id": board.id, "source": board.ats, "error_type": type(exc).__name__}
                )
                return None

        snapshots = await asyncio.gather(*(fetch_one(board) for board in requested))
        applied = []
        for snapshot in snapshots:
            if snapshot is None:
                continue
            try:
                result = (
                    catalog.verify_unchanged(engine, snapshot.board)
                    if snapshot.parsed is None
                    else catalog.apply_snapshot(
                        engine, snapshot.board, snapshot.parsed, snapshot.etag, snapshot.modified
                    )
                )
                for key, value in result.items():
                    stats[key] += value
                stats["boards"] += 1
                applied.append(snapshot.board.id)
            except Exception as exc:
                stats["errors"].append(
                    {"board_id": snapshot.board.id, "error_type": type(exc).__name__}
                )
        from remotefit.services.assessment import reassess

        stats["assessment"] = reassess(engine, source)
        if not stats["errors"]:
            stats["closed"] = catalog.close_absent(engine, applied, missing_threshold)
        completed = True
        return stats
    finally:
        catalog.finish_run(
            engine,
            run_id,
            stats,
            "Incomplete run; no closure reconciliation"
            if not completed
            else "One or more boards failed"
            if stats["errors"]
            else None,
        )
        if owned:
            await client.aclose()
