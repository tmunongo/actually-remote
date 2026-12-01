import asyncio
import fcntl
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from remotefit.cli import app as cli
from remotefit.ops.refresh import CatalogRefresh
from remotefit.settings import Settings
from remotefit.store.database import build_engine
from remotefit.store.migrate import migrate
from remotefit.store.models import companies, fetch_runs, jobs
from remotefit.web.app import create_app, lifespan


@pytest.fixture
def refresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/refresh.db")
    migrate()
    settings = Settings(AUTO_INGEST=True)
    engine = build_engine(settings.database_url)
    yield CatalogRefresh(engine, settings)
    engine.dispose()


def test_schedule_survives_restarts_and_retries_failed_runs(refresh):
    assert refresh.due_in() == 0
    instant = datetime.now(UTC) - timedelta(hours=1)
    with refresh.engine.begin() as conn:
        conn.execute(
            fetch_runs.insert().values(source="all", status="ok", finished_at=instant.isoformat())
        )
    assert 6.9 * 3600 < refresh.due_in() <= 7 * 3600
    with refresh.engine.begin() as conn:
        conn.execute(
            fetch_runs.insert().values(
                source="all", status="failed", finished_at=datetime.now(UTC).isoformat()
            )
        )
    assert 890 < refresh.due_in() <= 900
    with refresh.engine.begin() as conn:
        conn.execute(fetch_runs.insert().values(source="all", status="running"))
    assert refresh.due_in() == 0


def test_only_one_timer_can_own_the_database(refresh):
    lock = Path(f"{refresh.engine.url.database}.ingest-timer.lock")
    with lock.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(ValueError, match="Another timer"):
            asyncio.run(refresh.run(once=True))


def test_local_lifespan_starts_repeats_and_stops_refresh(refresh, monkeypatch):
    repeated = threading.Event()
    calls = []

    async def fetch(self):
        calls.append(True)
        if len(calls) >= 2:
            repeated.set()
        return 0

    monkeypatch.setattr(CatalogRefresh, "fetch", fetch)
    # Accelerate the schedule without changing the production setting bounds.
    settings = refresh.settings.model_copy(update={"ingest_interval_hours": 0.00001})
    app = create_app(settings)
    with TestClient(app, base_url="http://localhost:8000") as client:
        assert repeated.wait(2), "App startup must fetch immediately and schedule another pass"
        assert client.get("/healthz").status_code == 200
    count = len(calls)
    assert count >= 2
    # Shutdown releases the lease, allowing a new worker to take over.
    asyncio.run(refresh.run(once=True))
    assert len(calls) == count + 1


def test_disabling_automatic_refresh_keeps_web_fixture_offline(refresh, monkeypatch):
    fetch = AsyncMock(return_value=0)
    monkeypatch.setattr(CatalogRefresh, "fetch", fetch)
    app = create_app(refresh.settings.model_copy(update={"auto_ingest": False}))
    with TestClient(app, base_url="http://localhost:8000") as client:
        assert client.get("/healthz").status_code == 200
    fetch.assert_not_called()


@pytest.mark.parametrize("force", [False, True])
def test_child_uses_configured_database_and_is_terminated_on_shutdown(refresh, monkeypatch, force):
    class Process:
        returncode = None

        def __init__(self):
            self.started = asyncio.Event()
            self.stopped = asyncio.Event()

        async def wait(self):
            self.started.set()
            await self.stopped.wait()
            return self.returncode

        def terminate(self):
            self.returncode = -15
            self.stopped.set()

    async def scenario():
        process = Process()
        spawn = AsyncMock(return_value=process)
        monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
        task = asyncio.create_task(refresh.fetch(force=force))
        await process.started.wait()
        assert spawn.call_args.args[3:] == (("ingest", "--force") if force else ("ingest",))
        assert spawn.call_args.kwargs["env"]["DATABASE_URL"] == refresh.settings.database_url
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert process.returncode == -15

    asyncio.run(scenario())


def test_force_respects_external_writer_and_can_retry_a_failed_launch(refresh, monkeypatch):
    from remotefit.ops.writer import writer_lock

    async def scenario():
        fetch = AsyncMock(side_effect=[OSError(), 0])
        monkeypatch.setattr(refresh, "fetch", fetch)
        with writer_lock(refresh.engine):
            refresh.request_refetch()
            assert refresh.status()["state"] == "busy"
            fetch.assert_not_called()
        refresh.request_refetch()
        assert refresh.task is not None and await refresh.task == 1
        assert refresh.status()["state"] == "start_failed"
        refresh.request_refetch()
        assert await refresh.task == 0
        assert fetch.await_count == 2

    asyncio.run(scenario())


def test_partial_fetch_retries_and_timer_survives_errors(refresh, monkeypatch):
    class Done(Exception):
        pass

    async def scenario():
        waits = []
        fetch = AsyncMock(side_effect=[1, TimeoutError(), RuntimeError("private error"), 0])
        monkeypatch.setattr(refresh, "fetch", fetch)

        async def sleep(delay):
            waits.append(delay)
            if len(waits) == 5:
                raise Done

        monkeypatch.setattr("remotefit.ops.refresh.asyncio.sleep", sleep)
        with pytest.raises(Done):
            await refresh.run()
        assert waits == [0, 900, 60, 60, 8 * 3600]
        assert fetch.await_count == 4

    asyncio.run(scenario())


def test_database_extensions_do_not_share_timer_locks(refresh, monkeypatch):
    async def scenario():
        started = asyncio.Event()

        async def busy_fetch():
            started.set()
            await asyncio.Event().wait()
            return 0

        monkeypatch.setattr(refresh, "fetch", busy_fetch)
        first = asyncio.create_task(refresh.run())
        other_path = Path(refresh.engine.url.database).with_suffix(".sqlite")
        other_engine = build_engine(f"sqlite:///{other_path}")
        other = CatalogRefresh(other_engine, refresh.settings)
        other_fetch = AsyncMock(return_value=0)
        monkeypatch.setattr(other, "fetch", other_fetch)
        try:
            await started.wait()
            await other.run(once=True)
            other_fetch.assert_awaited_once()
        finally:
            first.cancel()
            await asyncio.gather(first, return_exceptions=True)
            other_engine.dispose()

    asyncio.run(scenario())


def test_web_timer_takes_over_when_existing_worker_stops(refresh, monkeypatch):
    async def scenario():
        worker_started = asyncio.Event()
        web_started = asyncio.Event()
        contended = asyncio.Event()
        original_sleep = asyncio.sleep

        async def fast_lock_retry(delay):
            if delay == 5:
                contended.set()
                await original_sleep(0)
            else:
                await original_sleep(delay)

        async def fetch(self):
            (worker_started if self is refresh else web_started).set()
            await asyncio.Event().wait()
            return 0

        monkeypatch.setattr("remotefit.ops.refresh.asyncio.sleep", fast_lock_retry)
        monkeypatch.setattr(CatalogRefresh, "fetch", fetch)
        worker = asyncio.create_task(refresh.run())
        app = create_app(refresh.settings)
        try:
            await asyncio.wait_for(worker_started.wait(), timeout=1)
            async with lifespan(app):
                await asyncio.wait_for(contended.wait(), timeout=1)
                assert not web_started.is_set()
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
                await asyncio.wait_for(web_started.wait(), timeout=1)
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)

    asyncio.run(scenario())


def test_failed_refresh_task_does_not_skip_web_cleanup(refresh, monkeypatch):
    async def scenario():
        failed = asyncio.Event()

        async def fail(self):
            failed.set()
            raise RuntimeError("synthetic refresh failure")

        monkeypatch.setattr(CatalogRefresh, "run", fail)
        app = create_app(refresh.settings)
        close = AsyncMock()
        dispose = Mock(wraps=app.state.engine.dispose)
        monkeypatch.setattr(app.state.generation, "close", close)
        monkeypatch.setattr(app.state.engine, "dispose", dispose)
        async with lifespan(app):
            await failed.wait()
        close.assert_awaited_once()
        dispose.assert_called_once()

    asyncio.run(scenario())


@pytest.mark.parametrize("ignores_termination", [False, True])
def test_refresh_deadline_terminates_stalled_child_and_releases_lock(
    refresh, monkeypatch, ignores_termination
):
    class Process:
        returncode = None

        def __init__(self):
            self.stopped = asyncio.Event()

        async def wait(self):
            await self.stopped.wait()
            return self.returncode

        def terminate(self):
            if ignores_termination:
                return
            self.returncode = -15
            self.stopped.set()

        def kill(self):
            self.returncode = -9
            self.stopped.set()

    async def scenario():
        process = Process()
        original_wait_for = asyncio.wait_for

        async def fast_wait_for(awaitable, timeout):
            return await original_wait_for(awaitable, timeout=min(timeout, 0.01))

        monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=process))
        monkeypatch.setattr(asyncio, "wait_for", fast_wait_for)
        monkeypatch.setattr("remotefit.ops.refresh.INGEST_TIMEOUT_SECONDS", 0.01, raising=False)
        task = asyncio.create_task(refresh.run(once=True))
        done, _ = await asyncio.wait({task}, timeout=0.2)
        if not done:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert done, "The refresh must enforce its own whole-process deadline"
        with pytest.raises(TimeoutError):
            await task
        assert process.returncode == (-9 if ignores_termination else -15)
        fetch = AsyncMock(return_value=0)
        monkeypatch.setattr(refresh, "fetch", fetch)
        await refresh.run(once=True)
        fetch.assert_awaited_once()

    asyncio.run(scenario())


def test_worker_once_propagates_nonzero_exit_despite_partial_job_writes(refresh, monkeypatch):
    async def partial_fetch(self):
        with self.engine.begin() as conn:
            conn.execute(
                companies.insert().values(id=1, name="Example", slug="example", first_seen_at="now")
            )
            conn.execute(
                jobs.insert().values(
                    company_id=1,
                    source="lever",
                    external_id="partial",
                    url="https://example.org/job",
                    title="Partially imported job",
                    first_seen_at="now",
                    last_seen_at="now",
                    content_hash="partial",
                )
            )
        return 7

    monkeypatch.setattr(CatalogRefresh, "fetch", partial_fetch)
    result = CliRunner().invoke(cli, ["worker", "--once"])
    assert result.exit_code != 0
    with refresh.engine.connect() as conn:
        assert conn.execute(jobs.select()).first() is not None
