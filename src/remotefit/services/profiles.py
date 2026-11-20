"""Profile validation, timezone defaults and identity-free Audience construction."""

import json
from datetime import UTC, datetime
from importlib.resources import files
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

import pycountry
from pydantic import BaseModel, Field, field_validator, model_validator

from remotefit.domain.audience import Audience, HiringMode
from remotefit.store.personal import PersonalStore

COUNTRIES = {c.alpha_2: c.name for c in pycountry.countries}
TIMEZONES = sorted(available_timezones())
DEFAULT_ZONES: dict[str, str] = {}
for line in files("tzdata.zoneinfo").joinpath("zone.tab").read_text().splitlines():
    if line and not line.startswith("#"):
        country, _, zone, *_rest = line.split("\t")
        DEFAULT_ZONES.setdefault(country, zone)
# Explicit familiar defaults for countries with multiple representative zones.
DEFAULT_ZONES.update(
    ZW="Africa/Harare",
    US="America/New_York",
    GB="Europe/London",
    DE="Europe/Berlin",
    IN="Asia/Kolkata",
    BR="America/Sao_Paulo",
)


class ProfileInput(BaseModel):
    resident_country: str
    timezone: str
    max_tz_difference_hours: float = Field(default=4, ge=0, le=24)
    work_authorizations: list[str] = Field(default_factory=list, max_length=50)
    accepted_hiring_modes: list[HiringMode] = Field(
        default_factory=lambda: ["employee", "contractor", "eor"], min_length=1
    )
    role_families: list[str] = Field(default_factory=list, max_length=30)
    seniority: list[str] = Field(default_factory=list, max_length=30)
    keywords: list[str] = Field(default_factory=list, max_length=30)
    min_salary: float | None = Field(default=None, ge=0, le=1_000_000_000, allow_inf_nan=False)
    salary_currency: str | None = None
    default_min_label: Literal["confirmed", "likely", "unclear", "unlikely", "restricted"] = (
        "restricted"
    )
    digest_frequency: Literal["off", "weekly", "daily"] = "off"
    share_outcomes: bool = False

    @field_validator("resident_country")
    @classmethod
    def country(cls, value: str) -> str:
        value = value.upper()
        if value not in COUNTRIES:
            raise ValueError("Choose a valid country")
        return value

    @field_validator("work_authorizations")
    @classmethod
    def authorizations(cls, values: list[str]) -> list[str]:
        return sorted({cls.country(v) for v in values})

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        if value not in TIMEZONES:
            raise ValueError("Choose a valid IANA timezone")
        return value

    @field_validator("role_families", "seniority", "keywords")
    @classmethod
    def bounded_text(cls, values: list[str]) -> list[str]:
        if any(len(v) > 80 for v in values):
            raise ValueError("Each preference must be at most 80 characters")
        return list(dict.fromkeys(v.strip() for v in values if v.strip()))

    @field_validator("salary_currency")
    @classmethod
    def currency(cls, value: str | None) -> str | None:
        if not value:
            return None
        value = value.upper()
        if pycountry.currencies.get(alpha_3=value) is None:
            raise ValueError("Use a three-letter currency code")
        return value

    @model_validator(mode="after")
    def salary_requires_currency(self):
        if self.min_salary is not None and not self.salary_currency:
            raise ValueError("Choose a currency with your salary minimum")
        return self

    def storage(self) -> dict[str, Any]:
        data = self.model_dump()
        for name in (
            "work_authorizations",
            "accepted_hiring_modes",
            "role_families",
            "seniority",
            "keywords",
        ):
            data[f"{name}_json"] = json.dumps(data.pop(name))
        data["share_outcomes"] = int(self.share_outcomes)
        return data


def form_values(form) -> dict[str, Any]:
    country = str(form.get("resident_country", "")).upper()
    return {
        "resident_country": country,
        "timezone": str(form.get("timezone") or DEFAULT_ZONES.get(country, "UTC")),
        "max_tz_difference_hours": form.get("max_tz_difference_hours", "4"),
        "work_authorizations": form.getlist("work_authorizations"),
        "accepted_hiring_modes": form.getlist("accepted_hiring_modes"),
        **{
            k: [v.strip() for v in str(form.get(k, "")).split(",") if v.strip()]
            for k in ("role_families", "seniority", "keywords")
        },
        "min_salary": form.get("min_salary") or None,
        "salary_currency": form.get("salary_currency") or None,
        "default_min_label": form.get("default_min_label", "restricted"),
        "digest_frequency": form.get("digest_frequency", "off"),
        "share_outcomes": form.get("share_outcomes") == "on",
    }


def display_profile(stored: dict[str, Any]) -> dict[str, Any]:
    values = dict(stored)
    for name in (
        "work_authorizations",
        "accepted_hiring_modes",
        "role_families",
        "seniority",
        "keywords",
    ):
        values[name] = json.loads(values.pop(f"{name}_json") or "[]")
    for name in ("role_families", "seniority", "keywords"):
        values[name] = ", ".join(values[name])
    return values


def audience(values: dict[str, Any], at: datetime | None = None) -> Audience | None:
    country = values.get("resident_country")
    if not country or country not in COUNTRIES:
        return None
    timezone = values.get("timezone") or DEFAULT_ZONES.get(country, "UTC")
    try:
        offset = (at or datetime.now(UTC)).astimezone(ZoneInfo(timezone)).utcoffset()
    except ZoneInfoNotFoundError, ValueError:
        return None
    return Audience(
        resident_country=country,
        authorized_countries=frozenset(values.get("work_authorizations", [])),
        utc_offset=offset.total_seconds() / 3600 if offset else 0,
        max_tz_difference_hours=values.get("max_tz_difference_hours", 4),
        accepted_hiring_modes=frozenset(
            values.get("accepted_hiring_modes", ["employee", "contractor", "eor"])
        ),
    )


def summary(values: dict[str, Any]) -> str:
    viewer = audience(values)
    if viewer is None:
        return "Choose your resident country to personalize remote eligibility."
    extra = ", ".join(COUNTRIES[c] for c in sorted(viewer.authorized_countries))
    modes = ", ".join(sorted(viewer.accepted_hiring_modes))
    return (
        f"Your hiring estimates use {COUNTRIES[viewer.resident_country]} residence"
        f"{f', with work authorization for {extra}' if extra else ''}, "
        f"UTC{viewer.utc_offset:+g}, and include worldwide roles. "
        f"You accept {modes} hiring and up to "
        f"{viewer.max_tz_difference_hours:g} hours of timezone difference. "
        "Country and authorization settings are estimates of hiring eligibility, not guarantees."
    )


class ProfileService:
    def __init__(self, store: PersonalStore):
        self.store = store

    def get(self, user_id: int) -> dict[str, Any]:
        return display_profile(self.store.profile(user_id))

    def save(self, user_id: int, profile: ProfileInput) -> None:
        self.store.save_profile(user_id, profile.storage())

    def export(self, user_id: int) -> dict[str, Any]:
        return self.store.export(user_id)

    def delete(self, user_id: int) -> None:
        self.store.delete_account(user_id)
