"""A supervised ingestion timer shared by the local app and standalone worker.

Fetching runs in a child process so parsing and SQLite writes cannot block the
web event loop. The shared timer lease prevents duplicate schedules.
"""

import asyncio
import fcntl
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import Engine, select

from remotefit.settings import Settings
from remotefit.store.models import fetch_runs

logger = logging.getLogger("remotefit.refresh")
INGEST_TIMEOUT_SECONDS = 30 * 60


class CatalogRefresh:
    def __init__(self, engine: Engine, settings: Settings):
        self.engine, self.settings = engine, settings

    def due_in(self) -> float:
        """Keep the refresh cadence across restarts; interrupted runs are due now."""
        with self.engine.connect() as conn:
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
        if not run or not run["finished_at"]:
            return 0
        interval = self.settings.ingest_interval_hours * 3600 if run["status"] == "ok" else 900
        return max(
            0,
            interval
            - (datetime.now(UTC) - datetime.fromisoformat(run["finished_at"])).total_seconds(),
        )

    async def fetch(self) -> int:
        environment = os.environ | {
            "DATABASE_URL": self.settings.database_url,
            "BASE_URL": self.settings.base_url,
        }
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "remotefit.cli", "ingest", env=environment
        )
        try:
            return await asyncio.wait_for(process.wait(), timeout=INGEST_TIMEOUT_SECONDS)
        finally:
            if process.returncode is None:
                process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), timeout=5)
                except TimeoutError:
                    process.kill()
                    await process.wait()

    async def run(self, *, once: bool = False) -> None:
        database = self.engine.url.database
        if not database or database == ":memory:":
            raise ValueError("Automatic refresh requires a persistent database")
        lock_path = Path(f"{database}.ingest-timer.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with lock_path.open("a") as lock:
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if once:
                        raise ValueError("Another timer already owns this role") from None
                    await asyncio.sleep(5)
            delay = 0 if once else self.due_in()
            while True:
                await asyncio.sleep(delay)
                try:
                    code = await self.fetch()
                    if code:
                        if once:
                            raise RuntimeError(f"Ingestion exited with status {code}")
                        logger.warning("catalog_refresh_partial_or_failed")
                    delay = self.settings.ingest_interval_hours * 3600 if code == 0 else 900
                except Exception as exc:
                    logger.error("catalog_refresh_failed", extra={"error_type": type(exc).__name__})
                    delay = 60
                    if once:
                        raise
                if once:
                    return
