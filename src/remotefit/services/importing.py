"""ATS-only imports verify the complete public board, never scrape a pasted page."""

import json
import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from sqlalchemy import Engine
from starlette.concurrency import run_in_threadpool

from remotefit.auth.rate_limit import RateLimiter
from remotefit.domain.jobs import Board
from remotefit.ingest.adapters import ADAPTERS
from remotefit.netsafe import safe_fetch
from remotefit.netsafe.fetch import validate_url
from remotefit.ops.writer import writer_lock
from remotefit.services.assessment import reassess
from remotefit.store import catalog
from remotefit.store.imports import ensure_board, reserve_import

ATS_HOSTS = {
    "boards.greenhouse.io": "greenhouse",
    "job-boards.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",
    "jobs.ashbyhq.com": "ashby",
}
API_HOSTS = frozenset({"boards-api.greenhouse.io", "api.lever.co", "api.ashbyhq.com"})


def recognize(value: str) -> tuple[str, str, str | None]:
    host, _ = validate_url(value, frozenset(ATS_HOSTS))
    parts = [unquote(p) for p in urlsplit(value).path.strip("/").split("/") if p]
    source = ATS_HOSTS[host]
    if not parts or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", parts[0]):
        raise ValueError("Use a supported ATS board or job URL")
    identity = None
    if source != "greenhouse" and len(parts) == 3 and parts[-1] in {"apply", "application"}:
        parts = parts[:2]
    if source == "greenhouse":
        if len(parts) == 3 and parts[1] == "jobs" and parts[2].isdigit():
            identity = parts[2]
        elif len(parts) != 1:
            raise ValueError("Use a Greenhouse board or /jobs/ID URL")
        elif "gh_jid" in parse_qs(urlsplit(value).query):
            values = parse_qs(urlsplit(value).query)["gh_jid"]
            if len(values) != 1 or not values[0].isdigit():
                raise ValueError("Use a numeric Greenhouse job ID")
            identity = values[0]
    elif len(parts) == 2 and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", parts[1]):
        identity = parts[1]
    elif len(parts) != 1:
        raise ValueError("Use an ATS board or job URL")
    return source, parts[0], identity


class ImportService:
    def __init__(self, engine: Engine, limiter: RateLimiter, user_agent: str):
        self.engine, self.limiter, self.user_agent = engine, limiter, user_agent

    async def import_url(self, user_id: int, value: str) -> dict:
        with writer_lock(self.engine):
            return await self._import_url(user_id, value)

    async def _import_url(self, user_id: int, value: str) -> dict:
        source, token, identity = recognize(value.strip())
        if not self.limiter.allow("import-user", str(user_id), 10, 86400):
            raise PermissionError("Daily import limit reached; try again tomorrow")
        if not reserve_import(self.engine, user_id):
            raise PermissionError("Daily import limit reached; try again tomorrow")
        # The user URL is interpreted locally. The only request is to the public
        # API for that board, with DNS pinning and endpoint host allowlisting.
        candidate = Board.model_validate(dict(id=0, company_id=0, ats=source, token=token))
        response = await safe_fetch(
            ADAPTERS[source].endpoint(candidate),
            user_agent=self.user_agent,
            allowed_hosts=API_HOSTS,
        )
        return await run_in_threadpool(
            self._process, user_id, source, token, identity, candidate, response.body
        )

    def _process(self, user_id, source, token, identity, candidate, body):
        # Parsing/sanitizing a whole board is CPU work and must not block the
        # event loop while other visitors browse or complete sign-in.
        payload = json.loads(body)
        raw = ADAPTERS[source].list_jobs(candidate, payload)
        if identity and not any(str(r.payload["id"]) == identity for r in raw):
            raise ValueError("That job is not open on the employer's current board")
        if not raw:
            raise ValueError("This board has no open postings")
        # Normalize all records before registering or writing anything. An
        # invalid/partial response cannot mutate the existing board snapshot.
        normalized = [ADAPTERS[source].normalize(item) for item in raw]
        return self._store(user_id, source, token, payload, raw, normalized)

    def _store(self, user_id, source, token, payload, raw, normalized):
        board = ensure_board(self.engine, user_id, source, token)
        run_id = catalog.begin_run(self.engine, f"manual:{source}")
        stats: dict[str, Any] = {}
        try:
            catalog.record_board_raw(self.engine, board, json.dumps(payload).encode())
            parsed = [
                (item.model_copy(update={"board": board}), record)
                for item, record in zip(raw, normalized, strict=True)
            ]
            stats = catalog.apply_snapshot(self.engine, board, parsed, None, None)
            stats["assessment"] = reassess(self.engine, source, board_id=board.id)
            # No close_absent call: manual import does not advance absence runs.
            catalog.finish_run(self.engine, run_id, stats)
            return stats
        except Exception:
            catalog.finish_run(self.engine, run_id, stats, "Import processing failed")
            raise
