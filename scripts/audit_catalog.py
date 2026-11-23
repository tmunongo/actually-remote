"""Simulate remote search for an audience using the real catalogue and SQL verdicts."""

import argparse
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select

from remotefit.domain.audience import Audience
from remotefit.domain.search import SearchParams
from remotefit.services.eligibility_config import load_policy
from remotefit.settings import Settings
from remotefit.store.catalog import latest_refresh
from remotefit.store.database import build_engine
from remotefit.store.models import company_ats
from remotefit.store.search import SQLiteSearchIndex


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--country", default="ZW")
    parser.add_argument("--utc-offset", type=float, default=2)
    parser.add_argument("--tolerance", type=float, default=4)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    audience = Audience(
        resident_country=args.country.upper(),
        utc_offset=args.utc_offset,
        max_tz_difference_hours=args.tolerance,
    )
    engine = build_engine(Settings().database_url)
    try:
        index = SQLiteSearchIndex(engine, load_policy())
        query = SearchParams(sort="eligibility", label=["confirmed", "likely"])
        first = index.search(query, user_id=None, audience=audience)
        rows = list(first["rows"])
        page = first
        while page["more"]:
            last = page["rows"][-1]
            page = index.search(
                query,
                user_id=None,
                audience=audience,
                after={"value": last["order_value"], "date": last["order_date"], "id": last["id"]},
            )
            rows.extend(page["rows"])
        with engine.connect() as conn:
            boards = dict(
                conn.execute(
                    select(company_ats.c.status, func.count()).group_by(company_ats.c.status)
                ).all()
            )
        report = {
            "generated_at": datetime.now(UTC).isoformat(),
            "audience": audience.model_dump(mode="json"),
            "remote_jobs_by_label": first["facets"].get("label", {}),
            "confirmed_or_likely": len(rows),
            "companies": dict(Counter(row["company_name"] for row in rows).most_common()),
            "roles": dict(Counter(row["role_family"] for row in rows).most_common()),
            "first_page": [
                {
                    key: row[key]
                    for key in ("id", "title", "company_name", "eligibility_label", "url")
                }
                for row in first["rows"]
            ],
            "boards_by_status": boards,
            "last_refresh": latest_refresh(engine),
        }
        output = json.dumps(report, indent=2, sort_keys=True) + "\n"
        if args.output:
            args.output.write_text(output)
        else:
            print(output, end="")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
