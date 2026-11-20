import html
from typing import Any

from remotefit.domain.jobs import Board, JobRecord, RawJob
from remotefit.ingest.adapters.base import normalized, records, timestamp, token, workplace


class Ashby:
    def endpoint(self, board: Board) -> str:
        return (
            f"https://api.ashbyhq.com/posting-api/job-board/{token(board)}?includeCompensation=true"
        )

    def list_jobs(self, board: Board, payload: Any) -> list[RawJob]:
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise ValueError("Ashby snapshot lacks jobs")
        # Unlisted postings must never enter the public catalog.
        rows = records(board, payload["jobs"])
        if any(not isinstance(r.payload.get("isListed"), bool) for r in rows):
            raise ValueError("Ashby posting lacks isListed")
        return [r for r in rows if r.payload["isListed"]]

    def normalize(self, raw: RawJob) -> JobRecord:
        p = raw.payload
        if p.get("isListed") is not True:
            raise ValueError("Cannot publish an unlisted Ashby posting")
        markup = p.get("descriptionHtml") or f"<p>{html.escape(p.get('descriptionPlain', ''))}</p>"
        components = (p.get("compensation") or {}).get("summaryComponents") or []
        salary = next((c for c in components if c.get("compensationType") == "Salary"), {})
        return normalized(
            raw,
            title=p["title"],
            url=p["jobUrl"],
            apply_url=p.get("applyUrl"),
            markup=markup,
            location_raw=p.get("location"),
            department=p.get("department") or p.get("team"),
            workplace_type=workplace(p.get("workplaceType")),
            salary_min=salary.get("minValue"),
            salary_max=salary.get("maxValue"),
            salary_currency=salary.get("currencyCode"),
            salary_period=salary.get("interval"),
            employment_type=p.get("employmentType"),
            posted_at=timestamp(p.get("publishedAt")),
        )
