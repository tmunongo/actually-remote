"""Validated, serializable search state. No infrastructure or user identity."""

import hashlib
import json
from collections.abc import Mapping
from typing import ClassVar, Literal, NamedTuple, Self
from urllib.parse import urlencode

from pydantic import BaseModel, Field, field_validator, model_validator

from remotefit.domain.eligibility import Label


class SortColumn(NamedTuple):
    key: str
    label: str
    forward: str = "A to Z"
    reverse: str = "Z to A"


COLUMN_GROUPS = (
    (
        SortColumn("title", "Role"),
        SortColumn("company", "Company"),
        SortColumn("eligibility", "Eligibility", "Best first", "Lowest first"),
        SortColumn("scope", "Scope"),
    ),
    (SortColumn("location", "Location"), SortColumn("workplace", "Workplace")),
    (
        SortColumn("pay", "Pay", "High to low", "Low to high"),
        SortColumn("newest", "Posted", "Newest first", "Oldest first"),
        SortColumn("status", "Status"),
    ),
)
COLUMN_KEYS = {column.key for group in COLUMN_GROUPS for column in group}
MAX_CURSOR_LENGTH = 1024


def position_digest(row: Mapping) -> str:
    values = [row.get(key) for key in ("order_value", "order_group", "order_date")]
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


class SearchParams(BaseModel):
    column_groups: ClassVar = COLUMN_GROUPS
    q: str = Field(default="", max_length=120)
    role: list[str] = Field(default_factory=list, max_length=30)
    seniority: list[str] = Field(default_factory=list, max_length=30)
    label: list[Label] = Field(default_factory=list, max_length=5)
    source: str = Field(default="", max_length=40)
    scope: Literal["", "worldwide", "countries", "regions", "timezone", "unknown"] = ""
    workplace: Literal["any", "remote", "hybrid", "onsite", "unknown"] = "remote"
    salary: bool = False
    min_salary: float | None = Field(default=None, ge=0, le=1_000_000_000, allow_inf_nan=False)
    currency: str = Field(default="", pattern=r"^([A-Z]{3})?$")
    days: Literal[0, 1, 7, 30, 90] = 0
    status: Literal["", "saved", "applied", "hidden"] = ""
    sort: str = "newest"
    cursor: str = Field(default="", max_length=MAX_CURSOR_LENGTH)
    selected: int | None = Field(default=None, ge=1)
    country: str = Field(default="", pattern=r"^([A-Z]{2})?$")

    @property
    def sort_key(self) -> str:
        return self.sort.removeprefix("-")

    @property
    def sort_ascending(self) -> bool:
        ascending = self.sort_key not in {"newest", "salary", "pay"}
        return not ascending if self.sort.startswith("-") else ascending

    @field_validator("country", "currency", mode="before")
    @classmethod
    def uppercase_codes(cls, value):
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("days", mode="before")
    @classmethod
    def numeric_days(cls, value):
        return int(value) if isinstance(value, str) and value.isdigit() else value

    @model_validator(mode="after")
    def validate_filters(self) -> Self:
        if self.sort_key not in COLUMN_KEYS and self.sort not in {"salary", "relevance"}:
            raise ValueError("Choose a supported sort order")
        if any(not v or len(v) > 80 for v in self.role + self.seniority):
            raise ValueError("Role and seniority values must be 1–80 characters")
        if (self.min_salary is not None or self.sort == "salary") and not self.currency:
            raise ValueError("Choose a currency for an annual salary minimum or salary sort")
        if not self.q.strip() and self.sort == "relevance":
            self.sort = "newest"
        self.q = self.q.strip()
        self.role = list(dict.fromkeys(v.strip().lower() for v in self.role))
        self.seniority = list(dict.fromkeys(v.strip().lower() for v in self.seniority))
        return self

    def pairs(self, *, exclude: frozenset[str] = frozenset()) -> list[tuple[str, str]]:
        result = []
        for name, value in self.model_dump().items():
            if name in exclude or value is None or value == "" or value == [] or value is False:
                continue
            if name == "days" and not value:
                continue
            if isinstance(value, list):
                result.extend((name, str(item)) for item in value)
            else:
                result.append((name, "1" if value is True else str(value)))
        return result

    def url(self, path: str = "/", **changes) -> str:
        query = SearchParams.model_validate(self.model_dump() | changes)
        return path + "?" + urlencode(query.pairs())

    def reset_cursor(self, **changes) -> str:
        return self.url(cursor="", selected=None, **changes)
