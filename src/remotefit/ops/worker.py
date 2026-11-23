"""Timers with no queue framework. One ingest worker and one backup worker."""

import asyncio
import fcntl
import logging
import signal
import subprocess
import sys
import threading
from pathlib import Path

from sqlalchemy.engine import make_url

from remotefit.ops.logging import configure
from remotefit.settings import Settings


def run(role: str, *, once: bool = False) -> None:
    configure()
    settings = Settings()
    if role == "ingest":
        from remotefit.ops.refresh import CatalogRefresh
        from remotefit.store.database import build_engine
        from remotefit.store.migrate import migrate

        migrate()
        engine = build_engine(settings.database_url)

        async def scheduled_ingest():
            task = asyncio.create_task(CatalogRefresh(engine, settings).run(once=once))
            loop = asyncio.get_running_loop()
            for signum in (signal.SIGTERM, signal.SIGINT):
                loop.add_signal_handler(signum, task.cancel)
            try:
                await task
            except asyncio.CancelledError:
                pass
            finally:
                for signum in (signal.SIGTERM, signal.SIGINT):
                    loop.remove_signal_handler(signum)

        try:
            asyncio.run(scheduled_ingest())
        finally:
            engine.dispose()
        return
    if role == "backup":
        from remotefit.ops.backup import key_bytes

        if not settings.backup_key:
            raise ValueError("Backup timer requires BACKUP_KEY")
        key_bytes(settings.backup_key.get_secret_value())
    database = make_url(settings.database_url).database
    if not database or database == ":memory:":
        raise ValueError("Worker requires a persistent database")
    # Locks live in the shared volume, so deploy overlap cannot create two timers.
    lock_path = Path(database).with_suffix(f".{role}-timer.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    with lock_path.open("a") as lock:
        while not stop.is_set():
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if once:
                    raise ValueError("Another timer already owns this role") from None
                stop.wait(5)
        if stop.is_set():
            return
        while True:
            commands = [["ingest"]] if role == "ingest" else [["backup"], ["purge-expired"]]
            for command in commands:
                if stop.is_set():
                    return
                result = subprocess.run(
                    [sys.executable, "-m", "remotefit.cli", *command], check=False
                )
                if result.returncode:
                    logging.getLogger("remotefit.worker").error(
                        "scheduled_command_failed", extra={"error_type": command[0]}
                    )
            if once or stop.wait(
                settings.ingest_interval_hours * 3600 if role == "ingest" else 86400
            ):
                return
