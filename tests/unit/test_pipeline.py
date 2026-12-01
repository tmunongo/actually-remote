import asyncio
import json
from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy import insert, select, update

from remotefit.domain.jobs import Board
from remotefit.ingest.pipeline import Fetcher, ingest
from remotefit.ingest.reprocess import reparse
from remotefit.store.database import build_engine
from remotefit.store.migrate import migrate
from remotefit.store.models import (
    assessments,
    board_raw,
    companies,
    company_ats,
    fetch_runs,
    job_raw,
    jobs,
    signals,
)

URL = "https://api.lever.co/v0/postings/test?mode=json"
PAYLOAD = json.loads((Path(__file__).parents[1] / "adapters/fixtures/lever.json").read_text())


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path}/ingest.db"
    monkeypatch.setenv("DATABASE_URL", url)
    migrate()
    engine = build_engine(url)
    with engine.begin() as conn:
        conn.execute(
            insert(companies).values(id=1, name="Example", slug="example", first_seen_at="now")
        )
        conn.execute(
            insert(company_ats).values(
                id=1, company_id=1, ats="lever", board_token="test", status="unverified"
            )
        )
    yield engine
    engine.dispose()


def run(engine):
    return asyncio.run(ingest(engine))


def rows(engine):
    with engine.connect() as conn:
        return conn.execute(select(jobs).order_by(jobs.c.id)).mappings().all()


@respx.mock
def test_idempotence_retention_and_reparse(catalog):
    respx.get(URL).respond(200, json=PAYLOAD)
    assert run(catalog)["new"] == 3
    for _ in range(4):
        result = run(catalog)
        assert result["new"] == result["updated"] == 0
        assert result["seen"] == 3
    before = rows(catalog)
    assert reparse(catalog, "lever") == 3
    assert reparse(catalog, "lever") == 3
    assert rows(catalog) == before
    with catalog.connect() as conn:
        assert len(conn.execute(select(job_raw)).all()) == 9
        assert len(conn.execute(select(board_raw)).all()) == 3


@respx.mock
def test_two_consecutive_successful_absences_and_reopening(catalog):
    route = respx.get(URL).respond(200, json=PAYLOAD)
    run(catalog)
    route.respond(200, json=[])
    assert run(catalog)["closed"] == 0
    assert run(catalog)["closed"] == 3
    route.respond(200, json=PAYLOAD)
    assert run(catalog)["new"] == 0
    assert all(row["closed_at"] is None and row["missing_runs"] == 0 for row in rows(catalog))


@respx.mock
def test_partial_snapshot_and_network_failure_never_close(catalog):
    route = respx.get(URL).respond(200, json=PAYLOAD)
    run(catalog)
    route.respond(200, json=[])
    run(catalog)  # one successful absence
    before = rows(catalog)
    route.respond(200, json=[PAYLOAD[0], {"title": "broken"}])
    assert run(catalog)["errors"]
    assert rows(catalog) == before
    # Non-retryable HTTP failure also leaves liveness untouched.
    route.respond(403, json={"error": "denied"})
    assert run(catalog)["errors"]
    assert rows(catalog) == before
    with catalog.begin() as conn:
        conn.execute(update(company_ats).values(retry_at=None))
    route.mock(side_effect=httpx.ConnectError("network disconnected"))
    assert run(catalog)["errors"]
    assert rows(catalog) == before
    with catalog.connect() as conn:
        assert (
            conn.execute(select(fetch_runs.c.status).order_by(fetch_runs.c.id.desc())).first()[0]
            == "failed"
        )


@respx.mock
def test_other_board_failure_prevents_global_closure(catalog):
    route = respx.get(URL).respond(200, json=PAYLOAD)
    run(catalog)
    route.respond(200, json=[])
    run(catalog)
    with catalog.begin() as conn:
        conn.execute(
            insert(company_ats).values(
                company_id=1, ats="lever", board_token="bad", status="unverified"
            )
        )
    respx.get("https://api.lever.co/v0/postings/bad?mode=json").respond(404)
    assert run(catalog)["closed"] == 0
    assert all(row["missing_runs"] == 1 and row["closed_at"] is None for row in rows(catalog))


@respx.mock
def test_suppression_sticks(catalog):
    respx.get(URL).respond(200, json=PAYLOAD)
    run(catalog)
    with catalog.begin() as conn:
        conn.execute(update(jobs).where(jobs.c.id == 1).values(suppressed_at="now"))
    assert run(catalog)["seen"] == 2
    assert rows(catalog)[0]["suppressed_at"] == "now"
    with catalog.begin() as conn:
        conn.execute(update(companies).values(suppressed_at="now"))
    assert run(catalog)["boards"] == 0


@respx.mock
def test_conditional_request_and_304_verification(catalog):
    route = respx.get(URL).respond(200, json=PAYLOAD, headers={"ETag": '"snapshot"'})
    run(catalog)
    route.respond(304)
    assert run(catalog)["seen"] == 3
    assert route.calls.last.request.headers["If-None-Match"] == '"snapshot"'
    assert len(rows(catalog)) == 3


@pytest.mark.parametrize("status", [200, 304])
@respx.mock
def test_unchanged_ingestion_upgrades_extractor_version_even_without_signals(catalog, status):
    from remotefit.services.eligibility_config import load_policy
    from remotefit.store.assessments import latest

    payload = [
        *PAYLOAD,
        {
            "id": "no-evidence",
            "text": "Engineer",
            "hostedUrl": "https://example.org/jobs/no-evidence",
            "description": "Build software.",
        },
    ]
    route = respx.get(URL).respond(200, json=payload, headers={"ETag": '"unchanged"'})
    assert run(catalog)["new"] == 4
    hashes = [row["content_hash"] for row in rows(catalog)]
    # Reproduce a catalogue assessed by the previous extractor, including a job
    # with no signals whose version can only be detected on the assessment.
    with catalog.begin() as conn:
        conn.execute(update(signals).values(extractor_version="1"))
        conn.execute(update(assessments).values(model_version=load_policy().version))
    if status == 200:
        route.respond(200, json=payload)
    else:
        route.respond(304)
    result = run(catalog)
    assert result["new"] == result["updated"] == 0
    assert result["assessment"]["changed"] == 4
    assert [row["content_hash"] for row in rows(catalog)] == hashes
    with catalog.connect() as conn:
        for row in rows(catalog):
            current = latest(conn, row["id"])
            assert current is not None
            assert current.model_version == f"{load_policy().version}:extractor-2"
            assert all(signal.extractor_version == "2" for signal in current.signals)
        assert conn.execute(select(signals.c.id).where(signals.c.extractor_version == "1")).first()
    assert run(catalog)["assessment"]["changed"] == 0


@respx.mock
def test_redirect_and_oversized_response_rejected(catalog, monkeypatch):
    route = respx.get(URL).respond(302, headers={"Location": "http://127.0.0.1"})
    assert run(catalog)["errors"]
    monkeypatch.setattr("remotefit.ingest.pipeline.MAX_BYTES", 8)
    route.respond(200, json=PAYLOAD)
    assert run(catalog)["errors"]
    assert not rows(catalog)


@respx.mock
def test_fetch_concurrency_is_two_per_host():
    active = 0
    peak = 0

    async def reply(request):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        return httpx.Response(200, json=[])

    respx.route().mock(side_effect=reply)

    async def execute():
        async with httpx.AsyncClient() as client:
            fetcher = Fetcher(client)
            await asyncio.gather(
                *(
                    fetcher.fetch(Board(id=n, company_id=1, ats="lever", token=f"board{n}"))
                    for n in range(6)
                )
            )

    asyncio.run(execute())
    assert peak == 2


@respx.mock
def test_cancelled_run_never_reconciles_absence(catalog):
    respx.get(URL).respond(200, json=PAYLOAD)
    run(catalog)
    respx.get(URL).respond(200, json=[])
    run(catalog)
    before = rows(catalog)
    with catalog.begin() as conn:
        conn.execute(
            insert(company_ats).values(
                company_id=1, ats="lever", board_token="slow", status="unverified"
            )
        )
    started = asyncio.Event()

    async def interrupted_reply(request):
        started.set()
        await asyncio.Event().wait()
        return httpx.Response(200, json=[])

    respx.get("https://api.lever.co/v0/postings/slow?mode=json").mock(side_effect=interrupted_reply)

    async def interrupt():
        task = asyncio.create_task(ingest(catalog))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(interrupt())
    assert rows(catalog) == before
    with catalog.connect() as conn:
        latest = (
            conn.execute(select(fetch_runs).order_by(fetch_runs.c.id.desc())).mappings().first()
        )
        assert latest is not None and latest["status"] == "failed"


@respx.mock
def test_long_retry_after_is_deferred_without_retrying_early(catalog):
    route = respx.get(URL).respond(429, headers={"Retry-After": "120"})
    assert run(catalog)["errors"]
    assert route.call_count == 1


@respx.mock
def test_dead_board_negative_cache_does_not_touch_jobs(catalog):
    route = respx.get(URL).respond(200, json=PAYLOAD)
    run(catalog)
    before = rows(catalog)
    route.respond(404)
    assert run(catalog)["errors"]
    calls = route.call_count
    assert run(catalog)["boards"] == 0
    assert route.call_count == calls
    assert rows(catalog) == before
    with catalog.begin() as conn:
        conn.execute(update(company_ats).values(retry_at="2000-01-01T00:00:00+00:00"))
    route.respond(200, json=PAYLOAD)
    assert run(catalog)["seen"] == 3


@respx.mock
def test_reparse_does_not_depend_on_network_cooldown(catalog):
    route = respx.get(URL).respond(200, json=PAYLOAD)
    run(catalog)
    route.respond(404)
    run(catalog)
    before = rows(catalog)
    calls = route.call_count
    assert reparse(catalog, "lever") == 3
    assert route.call_count == calls
    assert rows(catalog) == before


@respx.mock
def test_forced_refetch_retries_deferred_boards_without_cached_validators(catalog):
    route = respx.get(URL).respond(200, json=PAYLOAD, headers={"ETag": '"before"'})
    assert run(catalog)["seen"] == 3
    route.respond(404)
    assert run(catalog)["errors"]
    assert run(catalog)["boards"] == 0
    route.respond(200, json=PAYLOAD, headers={"ETag": '"after"'})
    assert asyncio.run(ingest(catalog, force=True))["seen"] == 3
    assert "If-None-Match" not in route.calls.last.request.headers
    route.respond(304)
    assert run(catalog)["seen"] == 3
    assert route.calls.last.request.headers["If-None-Match"] == '"after"'


@respx.mock
def test_zimbabwe_remote_search_includes_greenhouse_location_variants(catalog):
    from remotefit.domain.audience import Audience
    from remotefit.domain.search import SearchParams
    from remotefit.services.eligibility_config import load_policy
    from remotefit.store.search import SQLiteSearchIndex

    with catalog.begin() as conn:
        conn.execute(update(company_ats).values(ats="greenhouse"))
    locations = ["Remote - Worldwide", "Home based - Africa", "Remote - United States"]
    payload = {
        "jobs": [
            {
                "id": n,
                "title": "Software Engineer",
                "absolute_url": f"https://example.org/jobs/{n}",
                "location": {"name": location},
                "content": "Build software.",
            }
            for n, location in enumerate(locations, 1)
        ],
        "meta": {"total": len(locations)},
    }
    respx.get("https://boards-api.greenhouse.io/v1/boards/test/jobs?content=true").respond(
        200, json=payload
    )
    assert run(catalog)["new"] == 3
    result = SQLiteSearchIndex(catalog, load_policy()).search(
        SearchParams(label=["confirmed"], sort="eligibility"),
        user_id=None,
        audience=Audience(resident_country="ZW", utc_offset=2, max_tz_difference_hours=4),
    )
    assert {row["location_raw"] for row in result["rows"]} == set(locations[:2])
