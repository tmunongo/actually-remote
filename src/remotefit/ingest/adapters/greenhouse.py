from typing import Any

from remotefit.domain.jobs import Board, JobRecord, RawJob
from remotefit.ingest.adapters.base import location_workplace, normalized, records, timestamp, token


class Greenhouse:
    def endpoint(self, board: Board) -> str:
        return f"https://boards-api.greenhouse.io/v1/boards/{token(board)}/jobs?content=true"

    def list_jobs(self, board: Board, payload: Any) -> list[RawJob]:
        if not isinstance(payload, dict) or payload.get("meta", {}).get("total") != len(
            payload.get("jobs", [])
        ):
            raise ValueError("Greenhouse snapshot total mismatch")
        return records(board, payload["jobs"])

    def normalize(self, raw: RawJob) -> JobRecord:
        p = raw.payload
        location = (p.get("location") or {}).get("name", "")
        departments = ", ".join(d["name"] for d in p.get("departments", []))
        ranges = p.get("pay_input_ranges") or []
        salary = ranges[0] if len(ranges) == 1 else {}
        return normalized(
            raw,
            title=p["title"],
            url=p["absolute_url"],
            markup=p.get("content", ""),
            location_raw=location,
            department=departments or None,
            workplace_type=location_workplace(location),
            salary_min=salary.get("min_cents", 0) / 100 if "min_cents" in salary else None,
            salary_max=salary.get("max_cents", 0) / 100 if "max_cents" in salary else None,
            salary_currency=salary.get("currency_type"),
            posted_at=timestamp(p.get("first_published")),
        )
