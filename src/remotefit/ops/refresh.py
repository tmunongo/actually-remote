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

from remotefit.ops.writer import writer_busy
from remotefit.settings import Settings
from remotefit.store.catalog import latest_refresh
from remotefit.store.models import fetch_runs

logger = logging.getLogger("remotefit.refresh")
INGEST_TIMEOUT_SECONDS = 30 * 60


class CatalogRefresh:
    def __init__(self, engine: Engine, settings: Settings):
        self.engine, self.settings = engine, settings
        self.task: asyncio.Task[int] | None = None
        self.started_at = ""
        self.busy_elsewhere = False
        self.manual_requested = False

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()

    def start(self, *, force: bool = False) -> asyncio.Task[int]:
        if self.task is None or self.task.done():
            self.started_at = datetime.now(UTC).isoformat()
            self.manual_requested = force
            self.task = asyncio.create_task(self._refetch() if force else self.fetch())
        return self.task

    def request_refetch(self) -> None:
        self.manual_requested = True
        if not self.running:
            self.busy_elsewhere = writer_busy(self.engine)
            if not self.busy_elsewhere:
                self.start(force=True)

    async def _refetch(self) -> int:
        try:
            return await self.fetch(force=True)
        except Exception as exc:
            logger.error("manual_refresh_failed", extra={"error_type": type(exc).__name__})
            return 1

    def status(self) -> dict:
        status = latest_refresh(self.engine)
        task = self.task
        if task is not None and not task.done():
            status["state"] = "running"
        elif self.busy_elsewhere or status["state"] == "running":
            if writer_busy(self.engine):
                if status["state"] != "running":
                    status["state"] = "busy"
            else:
                self.busy_elsewhere = False
                if status["state"] == "running":
                    status["state"] = "interrupted"
        elif task is not None and status["checked_at"] < self.started_at:
            if task.cancelled() or task.exception() or task.result():
                status["state"] = "start_failed"
        return status | {
            "automatic": self.settings.auto_ingest,
            "interval": self.settings.ingest_interval_hours,
            "manual": self.manual_requested and (self.running or self.busy_elsewhere),
        }

    async def close(self) -> None:
        if self.task is not None and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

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

    async def fetch(self, *, force: bool = False) -> int:
        environment = os.environ | {
            "DATABASE_URL": self.settings.database_url,
            "BASE_URL": self.settings.base_url,
        }
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "remotefit.cli",
            "ingest",
            *(["--force"] if force else []),
            env=environment,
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
                    if delay and not once and (remaining := self.due_in()) > 0:
                        delay = remaining
                        continue
                    code = await self.start()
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
