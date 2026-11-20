"""Eligibility's complete viewer context; contains no identity or I/O."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

HiringMode = Literal["employee", "contractor", "eor"]


class Audience(BaseModel):
    model_config = ConfigDict(frozen=True)
    resident_country: str
    authorized_countries: frozenset[str] = frozenset()
    utc_offset: float = Field(ge=-14, le=14)
    max_tz_difference_hours: float = Field(default=4, ge=0, le=24)
    accepted_hiring_modes: frozenset[HiringMode] = frozenset({"employee", "contractor", "eor"})
