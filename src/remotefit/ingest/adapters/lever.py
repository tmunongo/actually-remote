import html
from typing import Any

from remotefit.domain.jobs import Board, JobRecord, RawJob
from remotefit.ingest.adapters.base import normalized, records, timestamp, token, workplace


class Lever:
    def endpoint(self, board: Board) -> str:
        return f"https://api.lever.co/v0/postings/{token(board)}?mode=json"

    def list_jobs(self, board: Board, payload: Any) -> list[RawJob]:
        return records(board, payload)

    def normalize(self, raw: RawJob) -> JobRecord:
        p = raw.payload
        categories = p.get("categories") or {}
        salary = p.get("salaryRange") or {}
        markup = p.get("description", "")
        for item in p.get("lists", []):
            markup += (
                f"<h3>{html.escape(item.get('text', ''))}</h3><ul>{item.get('content', '')}</ul>"
            )
        markup += p.get("additional", "")
        return normalized(
            raw,
            title=p["text"],
            url=p["hostedUrl"],
            apply_url=p.get("applyUrl"),
            markup=markup,
            location_raw=categories.get("location"),
            department=categories.get("department") or categories.get("team"),
            workplace_type=workplace(p.get("workplaceType")),
            salary_min=salary.get("min"),
            salary_max=salary.get("max"),
            salary_currency=salary.get("currency"),
            salary_period=salary.get("interval"),
            employment_type=categories.get("commitment"),
            posted_at=timestamp(p.get("createdAt")),
        )
