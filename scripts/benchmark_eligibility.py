"""Offline 10k-row personalized SQL benchmark with all counts and facets."""

import json
import os
import statistics
import tempfile
import time
from pathlib import Path

from remotefit.domain.audience import Audience
from remotefit.domain.search import SearchParams
from remotefit.settings import Settings
from remotefit.store.database import build_engine
from remotefit.store.migrate import migrate
from remotefit.store.models import companies, jobs, metadata
from remotefit.store.search import SQLiteSearchIndex


def main():
    Settings.model_config["env_file"] = None
    for field in Settings.model_fields.values():
        if isinstance(field.alias, str):
            os.environ.pop(field.alias, None)
    with tempfile.TemporaryDirectory(prefix="remotefit-p4-benchmark-") as directory:
        url = f"sqlite:///{directory}/bench.db"
        os.environ["DATABASE_URL"] = url
        migrate()
        engine = build_engine(url)
        with engine.begin() as conn:
            conn.execute(
                companies.insert().values(id=1, name="Fixture", slug="fixture", first_seen_at="now")
            )
            conn.execute(
                jobs.insert(),
                [
                    dict(
                        id=n,
                        company_id=1,
                        source="lever",
                        external_id=str(n),
                        url="https://example.invalid",
                        title="Software engineer",
                        description_text="Build software in Python",
                        workplace_type="remote",
                        location_raw="Remote",
                        content_hash=str(n),
                        first_seen_at="2026-11-20",
                        last_seen_at="2026-11-20",
                    )
                    for n in range(1, 10001)
                ],
            )
            scope = metadata.tables["job_scope"]
            conn.execute(
                scope.insert(),
                [
                    dict(
                        job_id=n,
                        kind=("worldwide", "countries", "countries", "timezone", "unknown")[n % 5],
                        explicit=int(n % 5 != 4),
                        p_intl=0.25 if n % 5 == 4 else None,
                        hiring_mode="unknown",
                        utc_offset_min=-3 if n % 5 == 3 else None,
                        utc_offset_max=3 if n % 5 == 3 else None,
                        timezone_approximate=0,
                    )
                    for n in range(1, 10001)
                ],
            )
            country = metadata.tables["job_scope_country"]
            conn.execute(
                country.insert(),
                [
                    dict(job_id=n, country="US" if n % 5 == 1 else "ZW")
                    for n in range(1, 10001)
                    if n % 5 in {1, 2}
                ],
            )
        viewer = Audience(resident_country="ZW", utc_offset=2)
        index = SQLiteSearchIndex(engine)
        result = {}
        for name, query in {
            "all_eligibility": SearchParams(sort="eligibility"),
            "confirmed_likely": SearchParams(sort="eligibility", label=["confirmed", "likely"]),
            "text_eligibility": SearchParams(q="python", sort="eligibility"),
        }.items():
            times = []
            for _ in range(11):
                start = time.perf_counter()
                rows = index.search(query, user_id=None, audience=viewer)
                times.append((time.perf_counter() - start) * 1000)
            result[name] = {
                "first_ms": round(times[0], 2),
                "median_ms": round(statistics.median(times[1:]), 2),
                "p95_ms": round(max(times[1:]), 2),
                "matches": rows["total"],
            }
        report = {
            "jobs": 10000,
            "method": (
                "Personalized page, count and all disjunctive facets; "
                "10 warm samples; p95 uses maximum. No HTTP/network."
            ),
            "results": result,
        }
        Path("docs/p4-search-benchmark.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
        engine.dispose()


if __name__ == "__main__":
    main()
