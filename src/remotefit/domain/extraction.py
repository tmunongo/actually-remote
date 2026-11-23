"""Conservative rules: posting-specific geography beats company boilerplate."""

import re
from typing import Any

from remotefit.domain.eligibility import Assessment, EligibilityScope, Policy, Signal, combine
from remotefit.domain.gazetteer import Gazetteer

EXTRACTOR_VERSION = "2"

WORLD = (
    "\\bworldwide\\b|anywhere in the world|work from anyw"
    "here|work (?:from )?anywhere|globally remote|any c"
    "ountry|any timezone"
)
RESTRICT = (
    "(?:must (?:be (?:located|based)|reside|live)|(?:ca"
    "ndidates|applicants|hires|hiring|role|position|job"
    "|you)\\b[^.\\n]{0,45}?(?:based|located|resid|open to"
    "|available|eligible|only|in)|(?:authorized|authori"
    "sed|eligible|authorization|authorisation) to work|"
    "(?:we|can|currently) hire in)"
)


def extract(
    job: dict[str, Any], gazetteer: Gazetteer, policy: Policy, company_prior: float | None = None
) -> Assessment:
    signals: list[Signal] = []
    location = job.get("location_raw") or ""
    description = job.get("description_text") or ""
    url = job.get("url") or ""

    def add(kind: str, snippet: str, scope: EligibilityScope | None = None, field: str = "text"):
        weight = policy.weights.get(kind, 0)
        signals.append(
            Signal(
                kind=kind,
                polarity=1 if weight >= 0 else -1,
                weight=weight,
                scope=scope,
                snippet=snippet,
                source_url=url,
                extractor=f"rules.{field}",
                extractor_version=EXTRACTOR_VERSION,
            )
        )

    locations = [("location", location), *job.get("location_fields", [])]
    regions: set[str] = set()
    countries: set[str] = set()
    for _, value in locations:
        positive = re.split(r"\b(?:except|excluding)\b", value, flags=re.I)[0]
        if not re.search(r"time.?zones?|\b(?:UTC|GMT)[+−-]?\d", positive, re.I):
            regions |= gazetteer.regions_in(positive)
            countries |= gazetteer.countries_in(positive, location=True)
    countries = set(gazetteer.expand(regions, countries))
    excluded: set[str] = set()
    kind = "regions" if regions else "countries" if countries else "unknown"
    if (
        re.search(r"\b(worldwide|global|anywhere)\b", location, re.I)
        and not countries
        and not regions
    ):
        kind = "worldwide"
    if kind != "unknown":
        for field, value in locations:
            if value:
                add("worldwide" if kind == "worldwide" else "geography", value, field=field)
    constraints: list[tuple[set[str], set[str]]] = []
    ambiguous_only = False
    conflict = False
    world_quotes = []
    tz_low = tz_high = None
    approximate = False
    requires_auth = None
    mode = "unknown"
    # Short source clauses keep company addresses/benefit country lists from
    # being mistaken for a hiring restriction elsewhere in the paragraph.
    clauses = [value for _, value in locations if value] + [
        c for c in re.split(r"(?<=[.!?])\s+|\n", description) if c.strip()
    ]
    for clause in clauses:
        for match in re.finditer(WORLD, clause, re.I):
            prefix = clause[max(0, match.start() - 30) : match.start()]
            if re.search(r"\b(?:not|cannot|can't|never|no)\b", prefix, re.I):
                continue
            # Distribution of colleagues/customers is not an opening's scope.
            if re.search(
                r"(?:employees|customers|clients|offices|team members)\b.{0,30}$", prefix, re.I
            ):
                continue
            if (
                match.group().lower() == "worldwide"
                and not re.search(
                    "(?:remote|work|hire|hiring|candidates|locatio"
                    "n|based|open|available)\\b.{0,35}$",
                    prefix,
                    re.I,
                )
                and clause.strip().lower() != "worldwide"
            ):
                continue
            world_quotes.append(match.group())
            add("worldwide", match.group())
        exclusion = re.search(
            "\\b(?:except|excluding|not (?:available|open) "
            "(?:in|to)|cannot hire in)\\b([^.;\\n]{1,180})",
            clause,
            re.I,
        )
        if exclusion:
            values = gazetteer.countries_in(exclusion.group(1))
            reg = gazetteer.regions_in(exclusion.group(1))
            excluded |= set(gazetteer.expand(reg, values))
            if values or reg:
                add("exclusion", exclusion.group())
        restriction = re.search(RESTRICT, clause, re.I)
        only = re.search(
            "\\b(?:US|USA|U\\.S\\.|UK|United States|United Ki"
            "ngdom|Europe|EU|EMEA|Africa|Canada|Australia|"
            "India)\\s*[- ]only\\b",
            clause,
            re.I,
        )
        if restriction or only:
            # Ignore company benefit eligibility and equal-opportunity lists.
            if not re.search(
                "\\b(?:benefits|compensation|salary|pay range|e"
                "qual opportunity|regardless of|without regard"
                ")\\b",
                clause,
                re.I,
            ):
                span = clause[restriction.start() :] if restriction else clause
                allowed = gazetteer.countries_in(span, location=True)
                reg = gazetteer.regions_in(span)
                if allowed or reg:
                    if (
                        only
                        and not restriction
                        and countries
                        and set(gazetteer.expand(reg, allowed)) != countries
                    ):
                        ambiguous_only = True
                    constraints.append((allowed, reg))
                    add("geography", span[:500])
        auth = re.search(
            r"(?:authorized|authorised|eligible|authorization|authorisation) to work[^.;\n]{0,130}",
            clause,
            re.I,
        )
        if auth:
            requires_auth = True
            add("work_authorization", auth.group())
        exact = re.search(
            "(?:UTC|GMT)\\s*([+−-]?\\d{1,2}(?::\\d{2})?)\\s*(?:"
            "to|through|[-–—])\\s*(?:(?:UTC|GMT)\\s*)?([+−-]?"
            "\\d{1,2}(?::\\d{2})?)",
            clause,
            re.I,
        )
        within = re.search(
            r"within\s+(\d+(?:\.\d+)?)\s+hours?\s+(?:of|from)\s+(?:UTC|GMT)(?:\s*([+-]\d{1,2}))?",
            clause,
            re.I,
        )
        if exact:

            def offset(value):
                number, _, minutes = value.replace("−", "-").partition(":")
                if minutes and int(minutes) >= 60:
                    return None
                return float(number) + (int(minutes) / 60 if minutes else 0) * (
                    -1 if number.startswith("-") else 1
                )

            lo, hi = offset(exact[1]), offset(exact[2])
            if lo is not None and hi is not None and -14 <= lo <= hi <= 14:
                tz_low, tz_high = lo, hi
                add("timezone", exact.group())
        elif within:
            center, delta = float(within[2] or 0), float(within[1])
            tz_low, tz_high = max(-14, center - delta), min(14, center + delta)
            add("timezone", within.group())
        elif re.search(
            "\\boverlap\\b|(?:Europe(?:an)?|EMEA|APAC|Easter"
            "n|Central)\\s+(?:(?:or|and)\\s+Central\\s+)?time"
            ".?zones?|(?:EST|PST|Pacific|Eastern|Central|G"
            "MT[+-]\\d+)\\s+(?:hours|time|business)|\\d+(?:am"
            "|pm)\\s+to\\s+\\d+(?:am|pm)\\s+(?:Central|Eastern"
            "|Pacific)",
            clause,
            re.I,
        ):
            # Overlap does not determine a resident UTC interval; DST and working
            # hours remain unknown. Do not manufacture fixed EST/PST arithmetic.
            approximate = True
            match = re.search(
                r"[^.;\n]*(?:overlap|time.?zones?|Pacific|Eastern|Central)[^.;\n]*", clause, re.I
            )
            if match:
                add("timezone", match.group()[:500])
        for key, expression in (
            (
                "eor",
                "\\b(?:Deel|Remote\\.com|Oyster|Papaya Global|Mu"
                "ltiplier|Velocity Global|employer of record)\\"
                "b",
            ),
            (
                "contractor",
                r"\b(?:independent contractor|contractor (?:role|position|agreement))\b",
            ),
            ("us_benefits", r"401\s*\(?k\)?|\bW-2\b"),
            (
                "us_pay_transparency",
                "(?:California|Colorado|New York|Washington)\\s"
                "+(?:pay transparency|salary disclosure|pay ra"
                "nge)",
            ),
            ("remote_policy", r"\b(?:remote-first|fully distributed|asynchronous team)\b"),
            ("hybrid", r"\b(?:hybrid|on-site|onsite)\b"),
            ("relocation", r"\b(?:must relocate|relocation required)\b"),
        ):
            for match in re.finditer(expression, clause, re.I):
                if not re.search(
                    r"\bno\s*$", clause[max(0, match.start() - 8) : match.start()], re.I
                ):
                    add(key, match.group())
        hiring = re.search(
            "(?:this (?:is|role is|position is)|hired as|e"
            "ngaged as|hiring (?:an?|as))\\s+(?:an?\\s+)?(in"
            "dependent contractor|contractor|employee|empl"
            "oyer of record)\\b",
            clause,
            re.I,
        )
        if hiring:
            value = hiring[1].lower()
            mode = (
                "eor"
                if value == "employer of record"
                else "contractor"
                if "contractor" in value
                else "employee"
            )
            add("hiring_mode", hiring.group())
    if constraints:
        # Explicit residence/authorization language can narrow a location, but
        # generic worldwide company prose must not broaden a specific board tag.
        allowed_sets = [set(gazetteer.expand(r, c)) for c, r in constraints]
        allowed_union = set.intersection(*allowed_sets)
        region_union = set().union(*(r for _, r in constraints))
        base = set(gazetteer.expand(regions, countries))
        narrowed = allowed_union if not base or base & allowed_union else set()
        if base and region_union and not any(c for c, _ in constraints) and base <= narrowed:
            # A broad team/market region cannot widen a specific posting location.
            # Explicit country alternatives still follow the existing override rule.
            narrowed = base
        if ambiguous_only:
            narrowed = set()
        if not narrowed:
            conflict = True
            kind, regions, countries = "unknown", set(), set()
        else:
            countries = narrowed
            regions = region_union if not base else regions
            kind = "regions" if regions else "countries"
    elif kind == "unknown" and world_quotes:
        kind = "worldwide"
    if kind == "unknown" and not conflict and (tz_low is not None or approximate):
        kind = "timezone"
    scope = EligibilityScope(
        kind=kind,
        regions=frozenset(regions),
        countries=frozenset(countries),
        excluded_countries=frozenset(excluded),
        utc_offset_min=tz_low,
        utc_offset_max=tz_high,
        timezone_approximate=approximate,
        hiring_mode=mode,
        requires_work_authorization=requires_auth,
    )
    for signal in signals:
        if signal.kind in {
            "worldwide",
            "geography",
            "timezone",
            "exclusion",
            "hiring_mode",
            "work_authorization",
        }:
            signal.scope = scope
    return Assessment(
        explicit=kind != "unknown",
        scope=scope,
        p_intl=combine(signals, policy, company_prior),
        signals=signals,
        model_version=f"{policy.version}:extractor-{EXTRACTOR_VERSION}",
    )
