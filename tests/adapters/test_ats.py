import json
from pathlib import Path

import pytest

from remotefit.domain.jobs import Board
from remotefit.ingest.adapters import ADAPTERS

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("source", ["greenhouse", "lever", "ashby"])
def test_saved_real_payload_normalizes(source):
    board = Board(id=1, company_id=1, ats=source, token="example")
    payload = json.loads((FIXTURES / f"{source}.json").read_text())
    adapter = ADAPTERS[source]
    raw = adapter.list_jobs(board, payload)
    assert len(raw) == 3
    for row in raw:
        result = adapter.normalize(row)
        assert result.title and result.url.startswith("https://")
        assert len(result.description_text) > 50
        assert result.external_id.startswith("example:")
        assert result.content_hash == adapter.normalize(row).content_hash
        assert "<script" not in result.description_html_safe


@pytest.mark.parametrize(
    "source,payload",
    [
        ("greenhouse", {"jobs": [], "meta": {"total": 4}}),
        ("greenhouse", {"jobs": [{"title": "missing id"}], "meta": {"total": 1}}),
        ("lever", {"error": "not a complete list"}),
        ("lever", [{"id": "same"}, {"id": "same"}]),
        ("ashby", {"jobs": [{"id": "missing listed state"}]}),
    ],
)
def test_invalid_snapshot_is_never_treated_as_empty(source, payload):
    with pytest.raises(ValueError):
        ADAPTERS[source].list_jobs(Board(id=1, company_id=1, ats=source, token="example"), payload)


def test_ashby_unlisted_excluded_and_hybrid_is_not_remote():
    board = Board(id=1, company_id=1, ats="ashby", token="example")
    payload = json.loads((FIXTURES / "ashby.json").read_text())
    payload["jobs"][0]["isListed"] = False
    payload["jobs"][1].update(workplaceType="Hybrid", isRemote=True)
    raw = ADAPTERS["ashby"].list_jobs(board, payload)
    assert len(raw) == 2
    assert ADAPTERS["ashby"].normalize(raw[0]).workplace_type == "hybrid"


@pytest.mark.parametrize("token", ["../private", "x?path=y", "https://internal", "a/b", "a\r\nb"])
def test_board_cannot_change_fixed_request_host(token):
    with pytest.raises(ValueError):
        ADAPTERS["lever"].endpoint(Board(id=1, company_id=1, ats="lever", token=token))


def test_structured_salary_and_complete_lever_description():
    board = Board(id=1, company_id=1, ats="lever", token="example")
    payload = json.loads((FIXTURES / "lever.json").read_text())
    payload[0]["salaryRange"] = {
        "min": 80000,
        "max": 100000,
        "currency": "USD",
        "interval": "per-year",
    }
    payload[0]["lists"] = [{"text": "Duties", "content": "<li>Special evidence sentence</li>"}]
    result = ADAPTERS["lever"].normalize(ADAPTERS["lever"].list_jobs(board, payload)[0])
    assert result.salary_min == 80000 and result.salary_max == 100000
    assert result.salary_currency == "USD" and result.salary_period == "per-year"
    assert "Special evidence sentence" in result.description_text


@pytest.mark.parametrize(
    "location,expected",
    [
        ("Remote - EMEA", "remote"),
        ("Non-Remote", "unknown"),
        ("London (non remote)", "unknown"),
        ("Not remote", "unknown"),
        ("No remote work", "unknown"),
        ("United States (Remote)", "remote"),
        ("Home based - Worldwide", "remote"),
        ("Remote, Canada OR Remote, UK", "remote"),
        ("Remote / Hybrid - London", "hybrid"),
        ("On-site - London", "onsite"),
        ("London", "unknown"),
        ("Worldwide", "unknown"),
    ],
)
def test_greenhouse_explicit_workplace_preserves_location(location, expected):
    from remotefit.domain.jobs import RawJob

    raw = RawJob(
        board=Board(id=1, company_id=1, ats="greenhouse", token="example"),
        payload={
            "id": 1,
            "title": "Engineer",
            "absolute_url": "https://example.org/jobs/1",
            "location": {"name": location},
        },
    )
    job = ADAPTERS["greenhouse"].normalize(raw)
    assert job.workplace_type == expected
    assert job.location_raw == location
