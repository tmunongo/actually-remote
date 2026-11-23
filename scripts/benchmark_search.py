"""Repeatable offline search benchmark, including total count and all facets."""

import json
import os
import platform
import sqlite3
import statistics
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from remotefit.auth.repository import AuthStore
from remotefit.auth.security import COOKIE
from remotefit.domain.search import SearchParams
from remotefit.settings import Settings
from remotefit.store.database import build_engine
from remotefit.store.migrate import migrate
from remotefit.store.models import companies, jobs
from remotefit.store.search import SQLiteSearchIndex
from remotefit.web.app import create_app


def main() -> None:
    Settings.model_config["env_file"] = None
    for field in Settings.model_fields.values():
        if isinstance(field.alias, str):
            os.environ.pop(field.alias, None)
    with tempfile.TemporaryDirectory(prefix="actually-remote-benchmark-") as directory:
        os.environ["DATABASE_URL"] = f"sqlite:///{directory}/benchmark.db"
        os.environ["REMOTEFIT_ENV"] = "dev"
        os.environ["MAILER_BACKEND"] = "console"
        os.environ.pop("REMOTEFIT_DEV_AUTOLOGIN", None)
        migrate()
        engine = build_engine(os.environ["DATABASE_URL"])
        now = datetime.now(UTC)
        with engine.begin() as conn:
            conn.execute(
                companies.insert(),
                [
                    {
                        "id": n,
                        "name": f"Fixture company {n}",
                        "slug": f"fixture-{n}",
                        "first_seen_at": now.isoformat(),
                    }
                    for n in range(1, 101)
                ],
            )
            data = []
            for n in range(1, 10001):
                data.append(
                    {
                        "id": n,
                        "company_id": n % 100 + 1,
                        "source": ("greenhouse", "lever", "ashby")[n % 3],
                        "external_id": str(n),
                        "title": (
                            "Senior Python Engineer",
                            "Product Designer",
                            "Data Analyst",
                            "Sales Executive",
                            "Support Specialist",
                        )[n % 5],
                        "role_family": ("engineering", "design", "data", "sales", "support")[n % 5],
                        "seniority": "senior" if n % 5 == 0 else "unknown",
                        "workplace_type": "onsite" if n % 7 == 0 else "remote",
                        "url": "https://example.invalid/job",
                        "description_text": "Build reliable distributed systems using Python. "
                        * 20,
                        "salary_min": 80000,
                        "salary_max": 100000 + n,
                        "salary_currency": "USD" if n % 2 else "EUR",
                        "salary_period": "year",
                        "posted_at": (now - timedelta(days=n % 60)).isoformat(),
                        "first_seen_at": now.isoformat(),
                        "last_seen_at": now.isoformat(),
                        "content_hash": str(n),
                    }
                )
            conn.execute(jobs.insert(), data)
        index = SQLiteSearchIndex(engine)
        workloads = {
            "remote_newest": SearchParams(),
            "text_relevance": SearchParams(q="python engineer", sort="relevance"),
            "combined_filters": SearchParams(
                q="python", role=["engineering"], source="greenhouse", days=30
            ),
            "annual_salary": SearchParams(currency="USD", sort="salary", salary=True),
            "scope_text": SearchParams(scope="unknown", q="distributed", sort="relevance"),
        }
        results = {}
        for name, query in workloads.items():
            timings = []
            for _ in range(21):
                start = time.perf_counter()
                result = index.search(query, user_id=None)
                timings.append((time.perf_counter() - start) * 1000)
            warm = sorted(timings[1:])
            results[name] = {
                "first_ms": round(timings[0], 2),
                "median_ms": round(statistics.median(warm), 2),
                "p95_ms": round(warm[18], 2),
                "matches": result["total"],
            }
        request_results = {}
        app = create_app(Settings(BASE_URL="https://testserver", AUTO_INGEST=False))
        with TestClient(app, base_url="https://testserver") as client:
            for viewer in ("anonymous", "signed_in"):
                if viewer == "signed_in":
                    raw, _ = AuthStore(engine).dev_login("benchmark@example.org")
                    client.cookies.set(COOKIE, raw)
                timings = []
                for _ in range(21):
                    start = time.perf_counter()
                    response = client.get("/?q=python+engineer&workplace=remote&sort=relevance")
                    timings.append((time.perf_counter() - start) * 1000)
                    assert response.status_code == 200
                warm = sorted(timings[1:])
                request_results[viewer] = {
                    "first_ms": round(timings[0], 2),
                    "median_ms": round(statistics.median(warm), 2),
                    "p95_ms": round(warm[18], 2),
                }
        report = {
            "at": now.isoformat(),
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "architecture": platform.machine(),
            "jobs": 10000,
            "method": (
                "Full repository search: page, count, five disjunctive facet groups; "
                "20 warm samples/workload"
            ),
            "results": results,
            "request_method": (
                "In-process ASGI TestClient roundtrip, including auth, SQL, facets, "
                "view models and HTML; excludes network/TLS"
            ),
            "request_results": request_results,
        }
        Path("docs/search-benchmark.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
        engine.dispose()
        if (
            max(result["p95_ms"] for result in [*results.values(), *request_results.values()])
            >= 100
        ):
            raise SystemExit("Search budget exceeded")


if __name__ == "__main__":
    main()
