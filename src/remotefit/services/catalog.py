"""Browse use cases and formatted view models. Templates never query the database."""

import hashlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import yaml
from itsdangerous import BadSignature, URLSafeSerializer
from pydantic import BaseModel, Field

from remotefit.domain.audience import Audience
from remotefit.domain.eligibility import LABELS, Assessment, EligibilityScope, verdict
from remotefit.domain.matching import JobMatchView
from remotefit.domain.search import MAX_CURSOR_LENGTH, SearchParams, position_digest
from remotefit.services.eligibility_config import load_policy
from remotefit.services.matching import JobMatchService
from remotefit.services.profiles import COUNTRIES
from remotefit.store.personal import PersonalStore
from remotefit.store.search import SearchIndex

SCOPE_NAMES = {
    "worldwide": "Worldwide",
    "countries": "Country limits",
    "regions": "Region limits",
    "timezone": "Timezone limits",
    "unknown": "Unspecified",
}
SOURCE_NAMES = {"hn": "Hacker News"}


class OptionView(BaseModel):
    value: str
    label: str
    count: int
    selected: bool = False


class ChipView(BaseModel):
    label: str
    url: str


class JobView(BaseModel):
    id: int
    source: str
    title: str
    company: str
    location: str
    workplace: str
    scope: str
    scope_kind: str
    salary: str
    age: str
    date: str
    status: str
    detail_url: str
    select_url: str
    apply_url: str
    state_url: str
    description: str = ""
    description_html_safe: str = ""
    display_policy: str = "link_only"
    attribution: str = "Original employer posting"
    original_url: str = ""
    website: str = ""
    verified: str = ""
    verified_label: str = ""
    note: str = ""
    eligibility_label: str = ""
    eligibility_text: str = ""
    eligibility_glyph: str = "□"
    eligibility_explanation: str = ""
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    match: JobMatchView | None = None


class BrowseView(BaseModel):
    query: SearchParams
    rows: list[JobView]
    total: int
    facets: dict[str, list[OptionView]]
    chips: list[ChipView]
    detail: JobView | None = None
    detail_missing: bool = False
    next_url: str = ""
    first_url: str
    reset_url: str
    query_string: str
    searches: list[dict[str, Any]] = Field(default_factory=list)
    search_fields: list[tuple[str, str]]
    refresh: dict[str, Any] = Field(default_factory=dict)


def external_url(value: str | None) -> str:
    try:
        parsed = urlsplit(value or "")
        if (
            parsed.scheme in {"http", "https"}
            and parsed.hostname
            and not parsed.username
            and not parsed.password
        ):
            return value or ""
    except ValueError:
        pass
    return ""


def parse_search(values) -> SearchParams:
    data = {name: values.get(name) for name in SearchParams.model_fields if name in values}
    for name in ("role", "seniority", "label"):
        if name in values:
            data[name] = values.getlist(name)
    for name in ("min_salary", "selected"):
        if data.get(name) == "":
            data[name] = None
    query = SearchParams.model_validate(data)
    if query.country and query.country not in COUNTRIES:
        raise ValueError("Choose a valid country")
    return query


def age_and_date(row: dict[str, Any]) -> tuple[str, str]:
    date = row.get("posted_at") or row["first_seen_at"]
    try:
        dt = datetime.fromisoformat(date).astimezone(UTC)
        days = max(0, (datetime.now(UTC) - dt).days)
        age = "Today" if days == 0 else f"{days}d" if days < 14 else f"{days // 7}w"
        return (age if row.get("posted_at") else f"Seen {age.lower()}"), dt.isoformat()
    except ValueError, TypeError:
        return "Date unavailable", ""


def salary_text(row: dict[str, Any]) -> str:
    lower, upper = row.get("salary_min"), row.get("salary_max")
    if lower is None and upper is None:
        return "Not listed"

    def amount(value):
        return f"{value / 1000:g}k" if value >= 1000 else f"{value:g}"

    numbers = (
        f"{amount(lower)}–{amount(upper)}"
        if lower is not None and upper is not None
        else amount(lower if lower is not None else upper)
    )
    period = (row.get("salary_period") or "").lower()
    suffix = (
        "/yr"
        if period in {"year", "yearly", "annual", "annually", "per-year", "1 year"}
        else ("/hr" if period in {"hour", "hourly", "per-hour", "1 hour"} else period)
    )
    return f"{row.get('salary_currency') or ''} {numbers} {suffix}".strip()


class CatalogService:
    def __init__(
        self,
        index: SearchIndex,
        personal: PersonalStore,
        secret: str,
        policies: dict[str, Any] | None = None,
        matching: JobMatchService | None = None,
    ):
        self.index, self.personal = index, personal
        self.matching = matching
        self.signer = URLSafeSerializer(secret, salt="search-cursor-v1")
        if policies is None:
            path = Path(__file__).resolve().parents[3] / "config/sources.yaml"
            policies = yaml.safe_load(path.read_text()).get("sources", {}) if path.exists() else {}
        self.policies: dict[str, Any] = policies or {}

    def initial(self, user_id: int | None, country: str = "") -> SearchParams:
        data: dict[str, Any] = {"country": country, "sort": "eligibility"}
        if user_id is not None:
            profile = self.personal.profile(user_id)
            minimum = profile["default_min_label"]
            data["label"] = (
                list(LABELS[: LABELS.index(minimum) + 1])
                if minimum in LABELS and minimum != "restricted"
                else []
            )
            data |= {
                "q": " ".join(json.loads(profile["keywords_json"] or "[]"))[:120],
                "role": json.loads(profile["role_families_json"] or "[]"),
                "seniority": json.loads(profile["seniority_json"] or "[]"),
                "min_salary": profile["min_salary"],
                "currency": profile["salary_currency"] or "",
            }
        return SearchParams.model_validate(data)

    def _fingerprint(
        self, query: SearchParams, user_id: int | None, audience: Audience | None = None
    ) -> str:
        return hashlib.sha256(
            json.dumps(
                {
                    "query": query.model_dump(exclude={"cursor", "selected"}),
                    "viewer": user_id,
                    "audience": {
                        "resident_country": audience.resident_country,
                        "authorized_countries": sorted(audience.authorized_countries),
                        "utc_offset": audience.utc_offset,
                        "max_tz_difference_hours": audience.max_tz_difference_hours,
                        "accepted_hiring_modes": sorted(audience.accepted_hiring_modes),
                    }
                    if audience
                    else None,
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()

    def _after(
        self, query: SearchParams, user_id: int | None, audience: Audience | None = None
    ) -> dict[str, Any] | None:
        if not query.cursor:
            return None
        try:
            data = self.signer.loads(query.cursor)
            if (
                data["query"] != self._fingerprint(query, user_id, audience)
                or not isinstance(data["id"], int)
                or data["id"] < 1
            ):
                raise ValueError("Cursor belongs to a different search")
            if isinstance(data.get("lookup"), str):
                return data
            value = data["value"]
            key = query.sort_key
            if key == "newest":
                datetime.fromisoformat(value)
            elif key in {"title", "company", "location", "workplace", "status", "scope"}:
                if value is not None and not isinstance(value, str):
                    raise ValueError("Invalid text cursor")
            elif not (key == "pay" and value is None) and (
                not isinstance(value, (int, float)) or not math.isfinite(value)
            ):
                raise ValueError("Invalid cursor value")
            if key == "pay" and data["group"] is not None and not isinstance(data["group"], str):
                raise ValueError("Invalid pay group")
            if key == "eligibility" and (
                not isinstance(data["date"], str) or not 1 <= len(data["date"]) <= 128
            ):
                raise ValueError("Invalid cursor date")
            return data
        except BadSignature, KeyError, TypeError, ValueError:
            raise ValueError("This page link is invalid. Start from the first page.") from None

    def validate_page(
        self, query: SearchParams, user_id: int | None, audience: Audience | None = None
    ) -> None:
        self._after(query, user_id, audience)

    def _job(
        self, row: dict[str, Any], query: SearchParams, audience: Audience | None = None
    ) -> JobView:
        policy = self.policies.get(row["source"], {})
        display = policy.get("display_policy", "link_only")
        if display not in {"full", "excerpt", "link_only"}:
            display = "link_only"
        age, date = age_and_date(row)
        try:
            verified_label = (
                datetime.fromisoformat(row["last_seen_at"])
                .astimezone(UTC)
                .strftime("%d %b %Y, %H:%M UTC")
            )
        except ValueError:
            verified_label = "Time unavailable"
        original = external_url(row.get("url"))
        assessment = row.get("assessment")
        label = row.get("eligibility_label") or ""
        probability = row.get("eligibility_probability")
        explanation = ""
        if audience is not None and "assessment" in row:
            result = verdict(
                assessment or Assessment(explicit=False, scope=EligibilityScope()),
                audience,
                load_policy(),
            )
            label, probability, explanation = result.label, result.probability, result.explanation
        evidence = (
            [
                {
                    "snippet": signal.snippet,
                    "url": external_url(signal.source_url),
                    "weight": f"{signal.weight:+.2f}",
                    "kind": signal.kind.replace("_", " "),
                    "extractor": signal.extractor,
                    "version": signal.extractor_version,
                }
                for signal in assessment.signals
            ]
            if assessment
            else []
        )
        return JobView(
            eligibility_label=label,
            eligibility_text=(
                label.title() + (f" {probability:.0%}" if probability is not None else "")
            )
            if label
            else "",
            eligibility_glyph={
                "confirmed": "■",
                "likely": "◧",
                "unclear": "□",
                "unlikely": "△",
                "restricted": "⊠",
            }.get(label, "□"),
            eligibility_explanation=explanation,
            evidence=evidence,
            id=row["id"],
            source=row["source"],
            title=row["title"],
            company=row["company_name"],
            location=row.get("location_raw") or "Location not stated",
            workplace=row.get("workplace_type") or "unknown",
            scope=SCOPE_NAMES.get(row.get("scope_kind", "unknown"), "Unspecified"),
            scope_kind=row.get("scope_kind", "unknown"),
            salary=salary_text(row),
            age=age,
            date=date,
            status=row.get("personal_status") or "",
            state_url=f"/jobs/{row['id']}/state",
            detail_url=query.url(f"/jobs/{row['id']}", selected=None),
            select_url=query.url(selected=row["id"]),
            apply_url=external_url(row.get("apply_url")) or original,
            original_url=original,
            description=(row.get("description_text") or "")[:700],
            description_html_safe=row.get("description_html_safe") or "",
            display_policy=display,
            attribution=policy.get("attribution", "Original employer posting"),
            website=external_url(row.get("company_website")),
            verified=row["last_seen_at"],
            verified_label=verified_label,
            note=row.get("personal_note") or "",
        )

    def detail(
        self,
        job_id: int,
        query: SearchParams,
        *,
        user_id: int | None,
        audience: Audience | None = None,
    ) -> JobView | None:
        row = self.index.detail(job_id, user_id=user_id, audience=audience)
        if not row:
            return None
        job = self._job(row, query, audience)
        if self.matching is not None and user_id is not None:
            job.match = self.matching.view(user_id, row)
        return job

    def browse(
        self, query: SearchParams, *, user_id: int | None, audience: Audience | None = None
    ) -> BrowseView:
        if query.status and user_id is None:
            raise PermissionError("Sign in to filter your saved work")
        result = self.index.search(
            query, user_id=user_id, after=self._after(query, user_id, audience), audience=audience
        )
        facets = {}
        for name, counts in result["facets"].items():
            selected = getattr(query, name)
            values = set(counts) | (
                set(selected) if isinstance(selected, list) else {selected} if selected else set()
            )
            if name == "label" and audience is not None:
                values |= set(LABELS)
            labels = {"scope": SCOPE_NAMES, "source": SOURCE_NAMES}.get(name, {})
            facets[name] = [
                OptionView(
                    value=value,
                    label=str(labels.get(value, value.replace("_", " ").title())),
                    count=counts.get(value, 0),
                    selected=value in selected if isinstance(selected, list) else value == selected,
                )
                for value in sorted(
                    values, key=lambda value: LABELS.index(value) if name == "label" else value
                )
            ]
        chips = []
        for name, label in (
            ("q", "Search"),
            ("role", "Role"),
            ("seniority", "Seniority"),
            ("source", "Source"),
            ("scope", "Scope"),
            ("label", "Eligibility"),
            ("status", "Status"),
            ("salary", "Salary shown"),
            ("min_salary", "Annual minimum"),
            ("currency", "Currency"),
            ("days", "Posted within"),
        ):
            value = getattr(query, name)
            if (
                value is None
                or value == ""
                or value is False
                or value == []
                or (name == "days" and value == 0)
            ):
                continue
            if isinstance(value, list):
                chips.extend(
                    ChipView(
                        label=f"{label}: {v}",
                        url=query.reset_cursor(**{name: [x for x in value if x != v]}),
                    )
                    for v in value
                )
            else:
                changes = {
                    name: False
                    if name == "salary"
                    else None
                    if name == "min_salary"
                    else 0
                    if name == "days"
                    else ""
                }
                if name == "currency":
                    changes["min_salary"] = None
                    if query.sort == "salary":
                        changes["sort"] = "newest"
                if name == "source":
                    value = SOURCE_NAMES.get(value, value)
                chips.append(
                    ChipView(
                        label=f"{label}: {value}" if name != "salary" else label,
                        url=query.reset_cursor(**changes),
                    )
                )
        if query.workplace != "remote":
            chips.append(
                ChipView(
                    label=f"Workplace: {query.workplace}",
                    url=query.reset_cursor(workplace="remote"),
                )
            )
        next_url = ""
        if result["more"]:
            last = result["rows"][-1]
            anchor = {"query": self._fingerprint(query, user_id, audience), "id": last["id"]}
            cursor = self.signer.dumps(
                {
                    **anchor,
                    "value": last["order_value"],
                    "date": last["order_date"],
                    **({"group": last["order_group"]} if query.sort_key == "pay" else {}),
                }
            )
            if len(cursor) > MAX_CURSOR_LENGTH:
                cursor = self.signer.dumps(anchor | {"lookup": position_digest(last)})
            next_url = query.url(cursor=cursor, selected=None)
        detail = (
            self.detail(query.selected, query, user_id=user_id, audience=audience)
            if query.selected
            else None
        )
        return BrowseView(
            query=query,
            rows=[self._job(row, query, audience) for row in result["rows"]],
            total=result["total"],
            facets=facets,
            chips=chips,
            detail=detail,
            detail_missing=query.selected is not None and detail is None,
            next_url=next_url,
            first_url=query.url(cursor="", selected=None),
            reset_url=SearchParams(country=query.country, sort="eligibility").url(),
            query_string=urlencode(query.pairs()),
            searches=self.personal.searches(user_id) if user_id else [],
            search_fields=query.pairs(exclude=frozenset({"q", "cursor", "selected"})),
        )

    def set_state(self, user_id: int, job_id: int, status: str, note: str | None) -> bool:
        return self.personal.set_state(user_id, job_id, status, note)

    def save_search(self, user_id: int, name: str, query: SearchParams) -> int:
        return self.personal.save_search(
            user_id, name, urlencode(query.pairs(exclude=frozenset({"cursor", "selected"})))
        )

    def searches(self, user_id: int) -> list[dict[str, Any]]:
        return self.personal.searches(user_id)

    def open_search(self, user_id: int, search_id: int) -> str | None:
        row = self.personal.get_search(user_id, search_id)
        if row is None:
            return None
        values = parse_qs(row["query_string"], keep_blank_values=True)
        data = {k: v if k in {"role", "seniority", "label"} else v[-1] for k, v in values.items()}
        return SearchParams.model_validate(data).url()

    def delete_search(self, user_id: int, search_id: int) -> bool:
        return self.personal.delete_search(user_id, search_id)
