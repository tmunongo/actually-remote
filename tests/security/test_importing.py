import asyncio
import json
from pathlib import Path

import pytest
from sqlalchemy import func, select, update

from remotefit.auth.rate_limit import MemoryRateLimiter
from remotefit.auth.repository import AuthStore
from remotefit.netsafe.fetch import Fetched
from remotefit.services.importing import ImportService
from remotefit.store.database import build_engine
from remotefit.store.imports import reserve_import
from remotefit.store.migrate import migrate
from remotefit.store.models import companies, jobs

PAYLOAD = json.loads((Path(__file__).parents[1] / "adapters/fixtures/lever.json").read_text())


@pytest.fixture
def imported(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/import.db")
    migrate()
    engine = build_engine(f"sqlite:///{tmp_path}/import.db")
    _, auth = AuthStore(engine).dev_login("importer@example.org")

    async def fetch(*args, **kwargs):
        assert kwargs["allowed_hosts"] == frozenset(
            {"boards-api.greenhouse.io", "api.lever.co", "api.ashbyhq.com"}
        )
        return Fetched(
            "https://api.lever.co/v0/postings/test?mode=json",
            json.dumps(PAYLOAD).encode(),
            "application/json",
        )

    monkeypatch.setattr("remotefit.services.importing.safe_fetch", fetch)
    yield engine, auth.user.id
    engine.dispose()


def service(engine):
    return ImportService(engine, MemoryRateLimiter("synthetic-secret"), "Test/1")


def test_complete_board_import_deduplication_and_job_liveness(imported):
    engine, user_id = imported
    result = asyncio.run(service(engine).import_url(user_id, "https://jobs.lever.co/test"))
    assert result["new"] == 3
    again = asyncio.run(service(engine).import_url(user_id, "https://jobs.lever.co/test"))
    assert again["new"] == 0
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(jobs)).scalar_one() == 3
        assert (
            conn.execute(
                select(func.count()).select_from(jobs).where(jobs.c.closed_at.is_not(None))
            ).scalar_one()
            == 0
        )
    with pytest.raises(ValueError, match="not open"):
        asyncio.run(service(engine).import_url(user_id, "https://jobs.lever.co/test/nonexistent"))
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(jobs)).scalar_one() == 3


def test_suppressed_jobs_and_companies_cannot_be_reimported(imported):
    engine, user_id = imported
    asyncio.run(service(engine).import_url(user_id, "https://jobs.lever.co/test"))
    with engine.begin() as conn:
        conn.execute(update(jobs).values(suppressed_at="suppressed"))
    assert (
        asyncio.run(service(engine).import_url(user_id, "https://jobs.lever.co/test"))["seen"] == 0
    )
    with engine.begin() as conn:
        conn.execute(update(companies).values(suppressed_at="suppressed"))
    with pytest.raises(ValueError, match="unavailable"):
        asyncio.run(service(engine).import_url(user_id, "https://jobs.lever.co/test"))


def test_import_quota_survives_limiter_recreation(imported):
    engine, user_id = imported
    for _ in range(10):
        assert reserve_import(engine, user_id)
    assert not reserve_import(engine, user_id)
    with pytest.raises(PermissionError, match="Daily import limit"):
        asyncio.run(service(engine).import_url(user_id, "https://jobs.lever.co/test"))


def test_failed_import_cannot_mutate_catalog_and_quota_data_is_deleted_with_account(
    imported, monkeypatch
):
    from remotefit.store.models import audit_log, users
    from remotefit.store.personal import PersonalStore

    engine, user_id = imported

    async def partial(*args, **kwargs):
        return Fetched("https://api.lever.co", b'[{"text":"Missing identity"}]', "application/json")

    monkeypatch.setattr("remotefit.services.importing.safe_fetch", partial)
    with pytest.raises(ValueError):
        asyncio.run(service(engine).import_url(user_id, "https://jobs.lever.co/test"))
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(jobs)).scalar_one() == 0
    exported = PersonalStore(engine).export(user_id)
    assert any(row["action"] == "ats_import_attempt" for row in exported["audit_log"])
    PersonalStore(engine).delete_account(user_id)
    with engine.connect() as conn:
        assert conn.execute(select(users.c.id).where(users.c.id == user_id)).first() is None
        assert (
            conn.execute(select(audit_log.c.id).where(audit_log.c.user_id == user_id)).first()
            is None
        )
