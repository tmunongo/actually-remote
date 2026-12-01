"""Viewer-independent normalized catalog data. No infrastructure imports."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class Board(BaseModel):
    id: int
    company_id: int
    ats: Literal["greenhouse", "lever", "ashby", "hn"]
    token: str
    etag: str | None = None
    last_modified: str | None = None
    snapshot_ids: list[str] | None = None


class RawJob(BaseModel):
    board: Board
    payload: dict[str, Any]


class JobRecord(BaseModel):
    # Multi-employer feeds identify the employer per posting.
    company_name: str | None = Field(default=None, exclude=True)
    source: str
    external_id: str
    url: str
    apply_url: str
    title: str = Field(min_length=1)
    role_family: str
    seniority: str
    department: str | None = None
    location_raw: str | None = None
    workplace_type: Literal["remote", "hybrid", "onsite", "unknown"] = "unknown"
    description_text: str
    description_html_safe: str
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    employment_type: str | None = None
    posted_at: str | None = None
    content_hash: str
