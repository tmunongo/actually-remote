"""Viewer-independent facts and identity-free, transparent read-time verdicts."""

import math
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from remotefit.domain.audience import Audience

Label = Literal["confirmed", "likely", "unclear", "unlikely", "restricted"]
LABELS: tuple[Label, ...] = ("confirmed", "likely", "unclear", "unlikely", "restricted")


class EligibilityScope(BaseModel):
    model_config = ConfigDict(frozen=True)
    kind: Literal["worldwide", "regions", "countries", "timezone", "unknown"] = "unknown"
    regions: frozenset[str] = frozenset()
    countries: frozenset[str] = frozenset()
    excluded_countries: frozenset[str] = frozenset()
    utc_offset_min: float | None = Field(default=None, ge=-14, le=14)
    utc_offset_max: float | None = Field(default=None, ge=-14, le=14)
    hiring_mode: Literal["employee", "contractor", "eor", "any", "unknown"] = "unknown"
    requires_work_authorization: bool | None = None
    timezone_approximate: bool = False

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (
            self.utc_offset_min is not None
            and self.utc_offset_max is not None
            and self.utc_offset_min > self.utc_offset_max
        ):
            raise ValueError("Timezone bounds must be ordered")
        if (
            self.kind == "timezone"
            and not self.timezone_approximate
            and (self.utc_offset_min is None or self.utc_offset_max is None)
        ):
            raise ValueError("Exact timezone scope requires both bounds")
        if any(
            len(c) != 2 or not c.isupper() or not c.isalpha()
            for c in self.countries | self.excluded_countries
        ):
            raise ValueError("Country sets use ISO alpha-2 codes")
        return self


class Signal(BaseModel):
    kind: str
    polarity: int
    weight: float
    scope: EligibilityScope | None = None
    snippet: str
    source_url: str
    extractor: str
    extractor_version: str = "1"


class Assessment(BaseModel):
    explicit: bool
    scope: EligibilityScope
    p_intl: float | None = Field(default=None, gt=0, lt=1)
    signals: list[Signal] = Field(default_factory=list)
    model_version: str = "rules-v1"


class Policy(BaseModel):
    version: str = "rules-v1"
    base_rate: float = Field(default=0.25, gt=0, lt=1)
    explicit_yes: float = Field(default=0.97, gt=0, lt=1)
    explicit_no: float = Field(default=0.03, gt=0, lt=1)
    explicit_maybe: float = Field(default=0.50, gt=0, lt=1)
    confirmed: float = Field(default=0.90, gt=0, lt=1)
    likely: float = Field(default=0.65, gt=0, lt=1)
    unclear: float = Field(default=0.35, gt=0, lt=1)
    unlikely: float = Field(default=0.10, gt=0, lt=1)
    mode_cap: float = Field(default=0.34, gt=0, lt=1)
    weights: dict[str, float] = Field(default_factory=dict)
    caps: dict[str, float] = Field(default_factory=dict)

    @model_validator(mode="after")
    def ordered_thresholds(self) -> Self:
        if not self.unlikely < self.unclear < self.likely < self.confirmed:
            raise ValueError("Label thresholds must be strictly increasing")
        if self.mode_cap >= self.unclear or any(cap < 0 for cap in self.caps.values()):
            raise ValueError("Mode cap must be Unlikely or below; signal caps must be nonnegative")
        return self


class Verdict(BaseModel):
    label: Label
    probability: float | None
    geographic_match: str | None
    explanation: str


def evaluate(scope: EligibilityScope, audience: Audience) -> Literal["yes", "maybe", "no"] | None:
    if audience.resident_country in scope.excluded_countries:
        return "no"
    if scope.kind == "unknown":
        return None
    if scope.kind == "worldwide":
        result = "yes"
    elif scope.kind in {"countries", "regions"}:
        result = (
            "yes"
            if ({audience.resident_country} | audience.authorized_countries) & scope.countries
            else "no"
        )
    else:
        low, high = scope.utc_offset_min, scope.utc_offset_max
        if low is None or high is None:
            return "maybe"
        if low <= audience.utc_offset <= high:
            result = "yes"
        elif (
            audience.utc_offset + audience.max_tz_difference_hours >= low
            and audience.utc_offset - audience.max_tz_difference_hours <= high
        ):
            result = "maybe"
        else:
            result = "no"
    if result == "yes" and scope.timezone_approximate:
        return "maybe"
    return result


def verdict(assessment: Assessment, audience: Audience, policy: Policy) -> Verdict:
    match = evaluate(assessment.scope, audience)
    p = assessment.p_intl
    if assessment.explicit and match is not None:
        p = {"yes": policy.explicit_yes, "no": policy.explicit_no, "maybe": policy.explicit_maybe}[
            match
        ]
    mode = assessment.scope.hiring_mode
    mismatch = mode not in {"unknown", "any"} and mode not in audience.accepted_hiring_modes
    if mismatch and p is not None:
        p = min(p, policy.mode_cap)
    if assessment.explicit and match == "no":
        label: Label = "restricted"
    elif mismatch and p is None:
        label = "unlikely"
    elif p is None:
        label = "unclear"
    elif p < policy.unlikely:
        label = "restricted"
    elif p < policy.unclear:
        label = "unlikely"
    elif p < policy.likely:
        label = "unclear"
    elif assessment.explicit and match == "yes" and p >= policy.confirmed:
        label = "confirmed"
    else:
        label = "likely"
    explanation = (
        "Your accepted hiring modes exclude this posting’s hiring mode."
        if mismatch
        else "The stated scope permits your resident or authorized country."
        if match == "yes"
        else "The stated scope excludes your country or timezone."
        if match == "no"
        else "Timezone wording or overlap is approximate; confirm it with the employer."
        if match == "maybe"
        else "Based on international hiring signals, not measured country-specific odds."
        if p is not None
        else "No meaningful eligibility evidence found."
    )
    return Verdict(label=label, probability=p, geographic_match=match, explanation=explanation)


def combine(
    signals: list[Signal], policy: Policy, company_prior: float | None = None
) -> float | None:
    weighted = [s for s in signals if s.weight != 0]
    if not weighted and company_prior is None:
        return None
    prior = company_prior if company_prior is not None else policy.base_rate
    total = math.log(prior / (1 - prior))
    sums: dict[str, float] = {}
    for signal in weighted:
        sums[signal.kind] = sums.get(signal.kind, 0) + signal.weight
    for kind, value in sums.items():
        cap = policy.caps.get(kind, 3.5)
        total += max(-cap, min(cap, value))
    return max(0.001, min(0.999, 1 / (1 + math.exp(-max(-30, min(30, total))))))
