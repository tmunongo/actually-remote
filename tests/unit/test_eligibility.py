import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from remotefit.domain.audience import Audience
from remotefit.domain.eligibility import (
    Assessment,
    EligibilityScope,
    Policy,
    Signal,
    combine,
    evaluate,
    verdict,
)
from remotefit.domain.extraction import extract
from remotefit.services.eligibility_config import load_gazetteer, load_policy


def viewer(country="ZW", **values):
    return Audience(resident_country=country, utc_offset=2, **values)


@pytest.mark.parametrize(
    "text,countries",
    [
        ("United States", {"US"}),
        ("UK or Ireland", {"GB", "IE"}),
        ("San Francisco, CA", {"US"}),
        ("IN", {"IN"}),
        ("Work IN a team", set()),
        ("Georgia", set()),
        ("Congo", set()),
    ],
)
def test_country_aliases(text, countries):
    assert load_gazetteer().countries_in(text, location=True) == countries


@pytest.mark.parametrize("location", ["Remote, AMER", "Remote, Americas"])
def test_amer_location_overrides_worldwide_company_boilerplate(location):
    policy = load_policy()
    assessment = extract(
        {"location_raw": location, "description_text": "Work from anywhere in the world."},
        load_gazetteer(),
        policy,
    )
    assert verdict(assessment, viewer(), policy).label == "restricted"
    assert verdict(assessment, viewer(country="US"), policy).label == "confirmed"


def test_broad_regional_description_does_not_widen_explicit_country_location():
    policy = load_policy()
    assessment = extract(
        {
            "location_raw": "Remote - United Kingdom",
            "description_text": "We are hiring our first leader in EMEA.",
        },
        load_gazetteer(),
        policy,
    )
    assert verdict(assessment, viewer(), policy).label == "restricted"
    assert verdict(assessment, viewer(country="GB"), policy).label == "confirmed"


@given(st.sampled_from(list(load_gazetteer().regions)), st.sampled_from(["ZW", "US", "GB", "IN"]))
def test_region_expansion_is_union_and_idempotent(region, country):
    gazetteer = load_gazetteer()
    expanded = gazetteer.expand({region}, {country})
    assert country in expanded
    assert expanded == gazetteer.expand({region}, expanded)
    assert expanded == gazetteer.regions[region] | {country}


@given(st.sets(st.sampled_from(["US", "ZW", "GB", "IN", "DE"])))
def test_authorization_and_exclusion_precedence(countries):
    scope = EligibilityScope(kind="countries", countries=frozenset(countries))
    authorized = viewer(authorized_countries=frozenset({"US"}))
    assert evaluate(scope, authorized) == ("yes" if countries & {"US", "ZW"} else "no")
    assert (
        evaluate(scope.model_copy(update={"excluded_countries": frozenset({"ZW"})}), authorized)
        == "no"
    )


@given(
    st.floats(min_value=-14, max_value=14, allow_nan=False),
    st.floats(min_value=0, max_value=24, allow_nan=False),
)
def test_timezone_tolerance_never_turns_an_outside_offset_into_yes(offset, tolerance):
    scope = EligibilityScope(kind="timezone", utc_offset_min=-3, utc_offset_max=3)
    result = evaluate(
        scope, Audience(resident_country="ZW", utc_offset=offset, max_tz_difference_hours=tolerance)
    )
    if -3 <= offset <= 3:
        assert result == "yes"
    elif offset + tolerance >= -3 and offset - tolerance <= 3:
        assert result == "maybe"
    else:
        assert result == "no"


def test_modes_missing_evidence_and_probability_boundaries():
    policy = Policy()
    unknown = Assessment(explicit=False, scope=EligibilityScope())
    assert verdict(unknown, viewer(), policy).probability is None
    assert verdict(unknown, viewer(), policy).label == "unclear"
    for p, label in [
        (0.03, "restricted"),
        (0.10, "unlikely"),
        (0.35, "unclear"),
        (0.65, "likely"),
        (0.97, "likely"),
    ]:
        assert verdict(unknown.model_copy(update={"p_intl": p}), viewer(), policy).label == label
    employee = Assessment(
        explicit=True, scope=EligibilityScope(kind="worldwide", hiring_mode="employee")
    )
    result = verdict(employee, viewer(accepted_hiring_modes=frozenset({"contractor"})), policy)
    assert result.label == "unlikely" and result.probability == 0.34
    approximate = employee.model_copy(
        update={"scope": EligibilityScope(kind="worldwide", timezone_approximate=True)}
    )
    assert verdict(approximate, viewer(), policy).label == "unclear"


def test_repeated_signals_are_capped():
    signal = Signal(
        kind="eor",
        polarity=1,
        weight=1.8,
        snippet="Deel",
        source_url="https://example.org",
        extractor="test",
    )
    policy = load_policy()
    assert combine([signal] * 50, policy) == combine([signal] * 100, policy)
    assert combine([], policy) is None
    prior = combine([], policy, 0.3)
    assert prior is not None and math.isclose(prior, 0.3)


@pytest.mark.parametrize(
    "location,text,kind,countries,approx",
    [
        ("Remote", "Millions of customers worldwide.", "unknown", set(), False),
        ("Remote", "We do not hire worldwide.", "unknown", set(), False),
        ("Remote", "Work from anywhere in the world, except Zimbabwe.", "worldwide", set(), False),
        (
            "US; Canada",
            "Salary for United States only is $100,000.",
            "countries",
            {"US", "CA"},
            False,
        ),
        ("United States; Canada", "US Only)", "unknown", set(), False),
        (
            "Remote",
            "Candidates must reside in the UK. Candidates must reside in India.",
            "unknown",
            set(),
            False,
        ),
        (
            "Remote",
            "You must be located in Africa.",
            "regions",
            set(load_gazetteer().regions["AFRICA"]),
            False,
        ),
        ("Remote", "Europe timezones required.", "timezone", set(), True),
        ("Remote", "Overlap with PST hours required.", "timezone", set(), True),
        ("US", "This role is remote worldwide.", "countries", {"US"}, False),
    ],
)
def test_extraction_context_and_conflicts(location, text, kind, countries, approx):
    assessment = extract(
        {"location_raw": location, "description_text": text, "url": "https://example.org/job"},
        load_gazetteer(),
        load_policy(),
    )
    assert assessment.scope.kind == kind
    assert assessment.scope.countries == countries
    assert assessment.scope.timezone_approximate == approx
    for signal in assessment.signals:
        assert signal.snippet in location or signal.snippet in text


@pytest.mark.parametrize(
    "text,low,high",
    [
        ("UTC-3 to UTC+3", -3, 3),
        ("GMT+05:30 to GMT+09:30", 5.5, 9.5),
        ("within 3 hours of UTC", -3, 3),
        ("UTC-03:30 to UTC+3", -3.5, 3),
    ],
)
def test_timezone_phrases(text, low, high):
    result = extract({"description_text": text}, load_gazetteer(), load_policy())
    assert result.scope.kind == "timezone"
    assert (result.scope.utc_offset_min, result.scope.utc_offset_max) == (low, high)


def test_exclusions_in_location_and_south_america_membership():
    gazetteer = load_gazetteer()
    result = extract({"location_raw": "Worldwide except United States"}, gazetteer, load_policy())
    assert result.scope.kind == "worldwide"
    assert evaluate(result.scope, viewer("US")) == "no"
    assert evaluate(result.scope, viewer("ZW")) == "yes"
    south = gazetteer.expand(gazetteer.regions_in("South America"))
    assert "BR" in south and "AR" in south and "MX" not in south and "US" not in south


def test_secondary_ats_locations_and_remote_flag_is_not_global():
    from remotefit.domain.structured import location_fields

    values = location_fields(
        "ashby",
        {
            "isRemote": True,
            "address": {"postalAddress": {"addressCountry": "United States"}},
            "secondaryLocations": [{"location": "London, UK"}],
        },
    )
    result = extract({"location_fields": values}, load_gazetteer(), load_policy())
    assert result.scope.countries == {"US", "GB"}
    assert all(s.snippet in [v for _, v in values] for s in result.signals)
    assert location_fields("ashby", {"isRemote": True}) == []
    assert location_fields("lever", {"country": "DE"}) == [("country", "DE")]


@pytest.mark.parametrize(
    "text,kind",
    [
        ("UTC−3 to UTC+3", "timezone"),
        ("UTC+03:99 to UTC+5", "unknown"),
        ("UTC+5 to UTC-3", "unknown"),
    ],
)
def test_timezone_unicode_minus_and_invalid_ranges(text, kind):
    result = extract({"description_text": text}, load_gazetteer(), load_policy())
    assert result.scope.kind == kind
