import asyncio
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select, update

from remotefit.domain.jobs import Board
from remotefit.domain.search import SearchParams
from remotefit.ingest.adapters.hn import API, HackerNews
from remotefit.ingest.pipeline import ingest
from remotefit.ingest.reprocess import reparse
from remotefit.services.eligibility_config import load_policy
from remotefit.store.catalog import seed_companies
from remotefit.store.database import build_engine
from remotefit.store.migrate import migrate
from remotefit.store.models import companies, jobs
from remotefit.store.search import SQLiteSearchIndex

POST = {
    "id": 21,
    "parent": 20,
    "by": "poster",
    "type": "comment",
    "time": 1762117200,
    "text": (
        '<a href="https://example.org">Example</a> | Senior Software Engineer | '
        "REMOTE (Europe) | Full-time<p>Build compilers. Email us to apply.</p>"
    ),
    "kids": [22],
}


def test_monthly_feed_refreshes_edits_and_rolls_over_only_on_complete_snapshots(
    tmp_path, monkeypatch
):
    db = f"sqlite:///{tmp_path}/hn.db"
    monkeypatch.setenv("DATABASE_URL", db)
    migrate()
    engine = build_engine(db)
    seed_companies(engine, Path("config/seeds/companies.csv"))
    query = SearchParams(source="hn")
    index = SQLiteSearchIndex(engine, load_policy())
    submitted = [30, 20]
    story = {
        "id": 20,
        "type": "story",
        "by": "whoishiring",
        "title": "Ask HN: Who is hiring? (November 2025)",
        "time": 1762117200,
        "kids": [21, 24, 25, 26],
    }
    items: dict[int, dict | None] = {
        30: story | {"id": 30, "title": "Ask HN: Who wants to be hired? (November 2025)"},
        20: story,
        21: POST.copy(),
        24: {"id": 24, "deleted": True},
        25: {"id": 25, "dead": True},
        26: POST | {"id": 26, "text": "Thanks for sharing!"},
    }

    def respond(request):
        assert str(request.url).startswith(API + "/")
        if request.url.path.endswith("/user/whoishiring.json"):
            return httpx.Response(200, json={"id": "whoishiring", "submitted": submitted})
        item_id = int(request.url.path.rsplit("/", 1)[1].removesuffix(".json"))
        assert item_id != 22, "Replies are discussion"
        return httpx.Response(200, json=items[item_id])

    async def refresh():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await ingest(engine, source="hn", client=client)

    assert asyncio.run(refresh())["new"] == 1
    job = index.search(query, user_id=None)["rows"][0]
    assert job["company_name"] == "Example"
    assert job["title"] == "Senior Software Engineer"
    assert job["location_raw"] == "REMOTE (Europe)"
    assert job["url"] == job["apply_url"] == "https://news.ycombinator.com/item?id=21"
    assert job["posted_at"] == "2025-11-02T21:00:00+00:00"
    assert asyncio.run(refresh())["updated"] == 0
    items[21] = POST | {"text": POST["text"].replace("Software", "Platform")}
    assert asyncio.run(refresh())["updated"] == 1
    assert reparse(engine, "hn") == 1
    assert index.search(query, user_id=None)["rows"][0]["title"] == "Senior Platform Engineer"

    submitted.insert(0, 40)
    items[40] = story | {
        "id": 40,
        "title": "Ask HN: Who is hiring? (December 2025)",
        "time": 1764608400,
        "kids": [41, 42],
    }
    items[41] = POST | {"id": 41, "parent": 40, "text": "Elsewhere | Designer | ONSITE"}
    items[42] = None
    assert asyncio.run(refresh())["errors"]
    with engine.connect() as conn:
        assert conn.execute(select(jobs.c.missing_runs)).scalars().all() == [0]
    items[42] = {"id": 42, "deleted": True}
    assert asyncio.run(refresh())["new"] == 1
    assert asyncio.run(refresh())["closed"] == 1
    assert index.search(query, user_id=None)["total"] == 0
    results = index.search(SearchParams(source="hn", workplace="any"), user_id=None)
    assert [r["company_name"] for r in results["rows"]] == ["Elsewhere"]

    with engine.begin() as conn:
        conn.execute(
            update(companies).where(companies.c.name == "Elsewhere").values(suppressed_at="now")
        )
    assert asyncio.run(refresh())["seen"] == 0
    engine.dispose()


@pytest.mark.parametrize(
    "heading,workplace",
    [
        ("Example | Engineer | REMOTE (US only)", "remote"),
        ("Example | Engineer | Hybrid / remote", "hybrid"),
        ("Example | Engineer | London", "unknown"),
        ("Example - REMOTE backend dev - Europe", "remote"),
        ("Example is hiring a product designer", "unknown"),
    ],
)
def test_post_headers_do_not_infer_remote_work_from_thread_membership(heading, workplace):
    board = Board(id=1, company_id=1, ats="hn", token="whoishiring")
    adapter = HackerNews()
    raw = adapter.list_jobs(board, [POST | {"text": heading + "<p>Meet the team."}])[0]
    job = adapter.normalize(raw)
    assert job.workplace_type == workplace
    assert job.company_name == "Example"


@pytest.mark.parametrize(
    "heading",
    [
        "Update: this position has been filled.",
        "We are no longer accepting applications.",
        "Location: Canada | Remote: Yes | Willing to relocate: No",
    ],
)
def test_closed_post_and_candidate_profile_are_skipped(heading):
    board = Board(id=1, company_id=1, ats="hn", token="whoishiring")
    assert not HackerNews().list_jobs(board, [POST | {"text": heading + "<p>" + POST["text"]}])
