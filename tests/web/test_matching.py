"""Match ratings cost compute only on explicit requests and survive later visits."""

import asyncio
import json
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from selectolax.lexbor import LexborHTMLParser
from sqlalchemy import delete, insert, select, update

from remotefit.career.models import Achievement, CareerBlock, CareerProfile, WritingSettings
from remotefit.domain.matching import MatchRating
from remotefit.services.matching import INSTRUCTION, JobMatchService
from remotefit.settings import Settings
from remotefit.store.clock import instant
from remotefit.store.models import companies, job_matches, jobs, users
from remotefit.web.app import create_app

BASE = "http://localhost:8000"
RATING = {
    "score": 82,
    "summary": "Your Python backend experience fits this role well.",
    "strengths": ["Python API delivery is evidenced in your career profile."],
    "gaps": ["Experience leading distributed teams is not evidenced."],
}


class FakeWriter:
    def __init__(self):
        self.calls = []
        self.result = json.dumps(RATING)
        self.error = None

    async def complete(self, provider, api_key, model, instruction, payload, schema):
        self.calls.append((model, payload, schema))
        await asyncio.sleep(0)
        if self.error:
            raise self.error
        return self.result


@pytest.fixture
def matching(tmp_path, monkeypatch):
    from remotefit.store.migrate import migrate

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/matching.db")
    migrate()
    app = create_app(Settings())
    owner = app.state.workspace.owner().id
    profile = CareerProfile(
        name="Sample Person",
        contacts=["private@example.org"],
        summary="Backend engineer.",
        skills=["Python"],
        blocks=[
            CareerBlock(
                heading="Engineer, Acme",
                bullets=[
                    Achievement(text="Built Python APIs.", in_base=False),
                    Achievement(text="PRIVATE_DISABLED_ACHIEVEMENT", enabled=False),
                ],
            )
        ],
    )
    app.state.career.save(owner, profile, 0)
    app.state.career.set_preferences(owner, WritingSettings(), "synthetic-match-key")
    with app.state.engine.begin() as conn:
        company = conn.execute(
            insert(companies).values(name="Example", slug="example", first_seen_at=instant())
        ).inserted_primary_key[0]
        for job_id in (1, 2):
            conn.execute(
                insert(jobs).values(
                    id=job_id,
                    company_id=company,
                    source="greenhouse",
                    external_id=str(job_id),
                    title="Senior Python Engineer",
                    url=f"https://example.org/jobs/{job_id}",
                    workplace_type="remote",
                    description_text="Build Python APIs and lead distributed teams. " * 30,
                    description_html_safe="<p>Build Python APIs.</p>",
                    first_seen_at=instant(),
                    last_seen_at=instant(),
                    content_hash=str(job_id),
                )
            )
    writer = FakeWriter()
    app.state.matching.writer = writer
    with TestClient(app, base_url=BASE) as client:
        tree = LexborHTMLParser(client.get("/jobs/1").text)
        token = tree.css_first('input[name="csrf_token"]')
        assert token is not None
        yield app, client, owner, writer, token.attributes["value"]


def calculate(client, token, job_id=1, *, fragment=True, query=""):
    return client.post(
        f"/jobs/{job_id}/match",
        data={"csrf_token": token, "query_string": query},
        headers={"Origin": BASE, **({"HX-Request": "true"} if fragment else {})},
        follow_redirects=False,
    )


def test_browsing_and_opening_jobs_never_generate_a_rating(matching):
    app, client, _, writer, _ = matching
    with patch.object(app.state.matching, "view", wraps=app.state.matching.view) as view:
        listing = client.get("/")
        assert listing.status_code == 200
        assert "/components/JobMatch.css" in listing.text
        assert view.call_count == 0  # Listing rows never even look up match inputs.
        for url in ("/jobs/1", "/?selected=1"):
            response = client.get(url)
            assert response.status_code == 200
            assert "Calculate match" in response.text
        response = client.get(
            "/?selected=2", headers={"HX-Request": "true", "HX-Target": "detail-panel"}
        )
        assert response.status_code == 200 and "Calculate match" in response.text
    assert writer.calls == []


def test_manual_rating_is_cached_private_and_reused_after_restart(matching):
    app, client, owner, writer, token = matching
    response = calculate(client, token)
    assert response.status_code == 200
    assert "82" in response.text and "Strong match" in response.text
    assert "Strengths" in response.text and "Gaps to consider" in response.text
    assert "<html" not in response.text and 'id="job-match-1"' in response.text
    assert len(writer.calls) == 1
    model, payload, schema = writer.calls[0]
    assert model == app.state.career.preferences(owner)[0].model
    assert schema is MatchRating
    assert len(payload["job"]["description"]) > 700
    assert "Built Python APIs." in json.dumps(payload)
    for private in ("private@example.org", "Sample Person", "PRIVATE_DISABLED_ACHIEVEMENT"):
        assert private not in json.dumps(payload)
    for url in ("/jobs/1", "/?selected=1"):
        assert "Strong match" in client.get(url).text
    assert "Calculate match" in client.get("/jobs/2").text
    assert calculate(client, token).status_code == 200
    assert len(writer.calls) == 1
    other = JobMatchService(app.state.matching.store, app.state.career, writer)
    row = app.state.catalog.index.detail(1, user_id=owner)
    cached = other.view(owner, row).rating
    assert cached is not None and cached.score == 82
    exported = client.get("/profile/export").json()
    assert len(exported["job_matches"]) == 1
    assert "synthetic-match-key" not in json.dumps(exported)
    # A saved estimate remains readable after removing the credential.
    app.state.career.set_preferences(owner, WritingSettings(), remove=True)
    assert "Strong match" in client.get("/jobs/1").text


@pytest.mark.parametrize("changed", ["career", "job", "model"])
def test_changed_inputs_require_an_explicit_new_calculation(matching, changed):
    app, client, owner, writer, token = matching
    assert calculate(client, token).status_code == 200
    if changed == "career":
        profile, revision, _ = app.state.career.get(owner)
        profile.skills.append("Go")
        app.state.career.save(owner, profile, revision)
    elif changed == "job":
        with app.state.engine.begin() as conn:
            conn.execute(update(jobs).where(jobs.c.id == 1).values(description_text="Go required."))
    else:
        app.state.career.set_preferences(owner, WritingSettings(model="gemini-different"))
    response = client.get("/jobs/1")
    assert "Calculate match" in response.text and "Strong match" not in response.text
    assert len(writer.calls) == 1
    assert calculate(client, token).status_code == 200
    assert len(writer.calls) == 2
    with app.state.engine.connect() as conn:
        assert len(conn.execute(select(job_matches)).all()) == 1


def test_concurrent_requests_share_one_paid_call(matching):
    app, _, owner, writer, _ = matching
    row = app.state.catalog.index.detail(1, user_id=owner)

    async def twice():
        return await asyncio.gather(*(app.state.matching.calculate(owner, row) for _ in range(2)))

    results = asyncio.run(twice())
    assert [rating.score for rating in results] == [82, 82]
    assert len(writer.calls) == 1


@pytest.mark.parametrize("missing", ["career", "key", "description"])
def test_missing_inputs_explain_setup_without_calling_the_model(matching, missing):
    app, client, owner, writer, token = matching
    if missing == "career":
        _, revision, _ = app.state.career.get(owner)
        app.state.career.save(owner, CareerProfile(name="Name only"), revision)
        expected = "Add your experience or skills"
    elif missing == "key":
        app.state.career.set_preferences(owner, WritingSettings(), remove=True)
        expected = "Add your Gemini API key"
    else:
        with app.state.engine.begin() as conn:
            conn.execute(update(jobs).where(jobs.c.id == 1).values(description_text=""))
        expected = "no stored description"
    response = client.get("/jobs/1")
    assert expected in response.text and "Calculate match" not in response.text
    response = calculate(client, token)
    assert response.status_code == 422 and expected in response.text
    assert writer.calls == []


@pytest.mark.parametrize("result", ["not json", json.dumps({**RATING, "score": 101})])
def test_invalid_model_output_is_not_saved_and_can_be_retried(matching, result):
    app, client, _, writer, token = matching
    writer.result = result
    response = calculate(client, token)
    assert response.status_code == 422
    assert "invalid match rating" in response.text and "Try again" in response.text
    with app.state.engine.connect() as conn:
        assert conn.execute(select(job_matches)).all() == []
    writer.result = json.dumps(RATING)
    assert calculate(client, token).status_code == 200


def test_provider_failure_is_safe_and_retryable(matching):
    _, client, _, writer, token = matching
    writer.error = RuntimeError("synthetic-match-key PRIVATE_CAREER_TEXT")
    response = calculate(client, token)
    assert response.status_code == 422 and "Could not calculate a match" in response.text
    assert "synthetic-match-key" not in response.text
    assert "PRIVATE_CAREER_TEXT" not in response.text
    writer.error = None
    assert calculate(client, token).status_code == 200


def test_native_form_preserves_search_context_and_csrf_is_required(matching):
    _, client, _, writer, token = matching
    assert client.get("/jobs/1/match").status_code == 405
    response = client.post("/jobs/1/match", headers={"Origin": BASE})
    assert response.status_code == 403 and not writer.calls
    response = calculate(client, token, fragment=False, query="q=Python&country=ZW&selected=1")
    assert response.status_code == 303
    target = urlsplit(response.headers["location"])
    assert target.path == "/jobs/1"
    params = parse_qs(target.query)
    assert params["q"] == ["Python"] and params["country"] == ["ZW"]
    assert "selected" not in params
    assert "Strong match" in client.get(response.headers["location"]).text


@pytest.mark.parametrize("unavailable", ["missing", "closed", "suppressed", "company"])
def test_unavailable_jobs_cannot_be_rated(matching, unavailable):
    app, client, _, writer, token = matching
    if unavailable == "missing":
        job_id = 99
    else:
        job_id = 1
        with app.state.engine.begin() as conn:
            if unavailable == "company":
                conn.execute(update(companies).values(suppressed_at=instant()))
            else:
                column = "closed_at" if unavailable == "closed" else "suppressed_at"
                conn.execute(update(jobs).where(jobs.c.id == 1).values(**{column: instant()}))
    assert calculate(client, token, job_id).status_code == 404
    assert writer.calls == []


def test_saved_ratings_are_owner_scoped_and_deleted_with_the_account(matching):
    app, client, owner, _, token = matching
    assert calculate(client, token).status_code == 200
    with app.state.engine.begin() as conn:
        conn.execute(
            insert(users).values(id=owner + 1, email="other@example.org", created_at=instant())
        )
        fingerprint = conn.execute(select(job_matches.c.fingerprint)).scalar_one()
    assert app.state.matching.store.get(owner + 1, 1, fingerprint) is None
    with app.state.engine.begin() as conn:
        conn.execute(delete(users).where(users.c.id == owner))
        assert conn.execute(select(job_matches)).all() == []


def test_switch_to_keyless_local_model_invalidates_same_model_name(matching):
    from remotefit.career.models import Provider

    app, client, owner, writer, token = matching
    assert calculate(client, token).status_code == 200
    gemini_model = app.state.career.preferences(owner)[0].model
    app.state.career.set_preferences(
        owner, WritingSettings(provider=Provider.LM_STUDIO, lm_studio_model=gemini_model)
    )
    assert "Calculate match" in client.get("/jobs/1").text
    assert calculate(client, token).status_code == 200
    assert writer.calls[-1][0] == gemini_model
    assert len(writer.calls) == 2


def test_lm_studio_authentication_failure_then_success_with_its_own_token(matching, respx_mock):
    import httpx

    from remotefit.career.models import Provider
    from remotefit.documents.writing import ModelWriter

    app, client, owner, _, token = matching
    app.state.matching.writer = ModelWriter("http://127.0.0.1:4321/v1")
    settings = WritingSettings(provider=Provider.LM_STUDIO, lm_studio_model="local/Gemma 2")
    app.state.career.set_preferences(owner, settings)
    endpoint = respx_mock.post("http://127.0.0.1:4321/v1/chat/completions")
    endpoint.respond(401, json={"error": "PRIVATE_CAREER_TEXT"})
    failed = calculate(client, token)
    assert failed.status_code == 422 and "LM Studio requires a valid API token" in failed.text
    assert "PRIVATE_CAREER_TEXT" not in failed.text
    assert "Authorization" not in endpoint.calls.last.request.headers

    app.state.career.set_preferences(owner, settings, "local-api-token")
    endpoint.mock(
        return_value=httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(RATING)}, "finish_reason": "stop"}]
            },
        )
    )
    assert calculate(client, token).status_code == 200
    request = endpoint.calls.last.request
    assert request.headers["Authorization"] == "Bearer local-api-token"
    body = json.loads(request.content)
    assert body["response_format"]["json_schema"]["name"] == "MatchRating"
    assert body["model"] == "local/Gemma 2"
    (user,) = body["messages"]
    assert user["role"] == "user" and user["content"].startswith(INSTRUCTION)
    assert json.loads(user["content"].removeprefix(INSTRUCTION))["job"]
    assert calculate(client, token).status_code == 200 and endpoint.call_count == 2
