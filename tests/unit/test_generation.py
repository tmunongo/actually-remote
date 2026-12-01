import asyncio
import json

import pytest

from remotefit.career.models import Achievement, CareerBlock, CareerProfile, WritingSettings
from remotefit.career.store import Conflict
from remotefit.documents.generation import FIT_INSTRUCTION, INSTRUCTION, Generation
from remotefit.documents.writing import FitProposal, TailoredApplication
from remotefit.settings import Settings
from remotefit.store.migrate import migrate
from remotefit.web.app import create_app


class Writer:
    def __init__(self, source_id, *, release=None, malformed=False, failure=None):
        self.source_id = source_id
        self.release = release
        self.malformed = malformed
        self.failure = failure
        self.calls = 0

    async def complete(self, provider, api_key, model, instruction, payload, schema):
        self.calls += 1
        if self.release:
            await self.release.wait()
        if self.failure:
            raise self.failure
        if self.malformed:
            return '{"summary":"not a complete document"}'
        if schema is FitProposal:
            return json.dumps({"resume_md": "# Sample Person\n\nA proposed shorter résumé."})
        assert "unused-disabled" not in json.dumps(payload)
        return json.dumps(
            {
                "summary": "A backend engineer building reliable APIs.",
                "skill_indices": [0],
                "achievements": [
                    {
                        "source_id": self.source_id,
                        "text": "Reduced processing time by 40% with Python.",
                    }
                ],
                "cover_body": (
                    "Dear Acme team,\n\nI build reliable APIs and improved "
                    "processing time by 40%. I would bring this experience "
                    "to your team.\n\nSample Person"
                ),
            }
        )


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/generation.db")
    migrate()
    app = create_app(Settings())
    owner = app.state.workspace.owner().id
    bullet = Achievement(text="Reduced processing time by 40% with Python.")
    profile = CareerProfile(
        name="Sample Person",
        contacts=["<sample@example.org>"],
        blocks=[
            CareerBlock(
                heading="Engineer, Acme",
                dates="2023 -- Present",
                bullets=[bullet, Achievement(text="unused-disabled", enabled=False)],
            )
        ],
        skills=["Python, SQL"],
    )
    app.state.career.save(owner, profile, 0)
    app.state.career.set_preferences(owner, WritingSettings(), "synthetic-key")
    draft = app.state.documents.create(
        owner,
        {"company": "Acme", "title": "Engineer", "description": "Build reliable APIs."},
        profile,
        "A4",
    )
    return app, owner, draft, bullet.id


async def finish(generation):
    await asyncio.gather(*generation.tasks)


def test_generation_selects_sources_measures_pdf_and_keeps_snapshot(local):
    app, owner, draft, source = local
    writer = Writer(source)
    generation = Generation(app.state.documents, app.state.career, writer)

    async def exercise():
        generation.start(owner, draft, 1, initial=True)
        await finish(generation)

    asyncio.run(exercise())
    result = app.state.documents.revision(owner, draft)
    assert result["number"] == 2 and "Engineer, Acme" in result["resume_md"]
    assert "2023 -- Present" in result["resume_md"]
    assert json.loads(result["sources_json"])[0]["id"] == source
    assert writer.calls == 1
    run = app.state.documents.runs(owner, draft)[0]
    assert run["status"] == "ready" and "uses only" in run["message"]
    assert "synthetic-key" not in app.state.documents.get(owner, draft)["career_snapshot_json"]


def test_sparse_one_page_generation_adds_unused_source_evidence(local):
    app, owner, draft, source = local
    saved = app.state.documents.get(owner, draft)
    profile = CareerProfile.model_validate_json(saved["career_snapshot_json"])
    extra = [
        Achievement(text="Designed durable database migrations with safe production rollbacks."),
        Achievement(text="Built developer tooling to diagnose query performance in production."),
    ]
    profile.blocks[0].bullets.extend(extra)
    draft = app.state.documents.create(owner, json.loads(saved["job_snapshot_json"]), profile, "A4")

    class ExpandingWriter(Writer):
        async def complete(self, provider, api_key, model, instruction, payload, schema):
            output = json.loads(
                await super().complete(provider, api_key, model, instruction, payload, schema)
            )
            if self.calls > 1:
                assert "fitting_feedback" in payload
                assert payload["previous_draft"]["achievements"] == output["achievements"]
                output["achievements"].extend(
                    {"source_id": achievement.id, "text": achievement.text} for achievement in extra
                )
            return json.dumps(output)

    writer = ExpandingWriter(source)
    generation = Generation(app.state.documents, app.state.career, writer)

    async def exercise():
        generation.start(owner, draft, 1, initial=True)
        await finish(generation)

    asyncio.run(exercise())
    assert writer.calls == 2, "A sparse first page must not discard available supporting evidence"
    result = app.state.documents.revision(owner, draft)
    assert all(achievement.text in result["resume_md"] for achievement in extra)
    assert len(json.loads(result["sources_json"])) == 3


@pytest.mark.parametrize("initial", [True, False])
def test_provider_failure_during_sparse_refinement_preserves_valid_proposal(local, initial):
    app, owner, draft, source = local
    saved = app.state.documents.get(owner, draft)
    profile = CareerProfile.model_validate_json(saved["career_snapshot_json"])
    profile.blocks[0].bullets.append(Achievement(text="Built a database debugging tool."))
    draft = app.state.documents.create(owner, json.loads(saved["job_snapshot_json"]), profile, "A4")
    first = app.state.documents.revision(owner, draft)

    class ProviderFailure(Exception):
        status_code = 503

    class FailingRefinementWriter(Writer):
        async def complete(self, provider, api_key, model, instruction, payload, schema):
            assert schema is TailoredApplication
            output = await super().complete(provider, api_key, model, instruction, payload, schema)
            if self.calls == 2:
                assert "fitting_feedback" in payload
                raise ProviderFailure("synthetic-key PRIVATE_CAREER_TEXT")
            return output

    writer = FailingRefinementWriter(source)
    generation = Generation(app.state.documents, app.state.career, writer)

    async def exercise():
        generation.start(owner, draft, 1, initial=initial)
        await finish(generation)

    asyncio.run(exercise())
    assert writer.calls == 2
    run = app.state.documents.runs(owner, draft)[0]
    assert run["status"] == "ready" and run["candidate_revision"] == 2
    result = app.state.documents.revision(owner, draft, 2)
    assert "A backend engineer building reliable APIs." in result["resume_md"]
    assert "Reduced processing time by 40% with Python." in result["resume_md"]
    assert "Dear Acme team" in result["cover_md"]
    assert [s["id"] for s in json.loads(result["sources_json"])] == [source]
    assert app.state.documents.revision(owner, draft, 1) == first
    assert app.state.documents.get(owner, draft)["current_revision"] == (2 if initial else 1)


@pytest.mark.parametrize("refinement", ["still-sparse", "overflows"])
def test_page_refinement_is_bounded_and_keeps_best_one_page_candidate(local, refinement):
    from remotefit.documents.rendering import render_document

    app, owner, draft, source = local
    saved = app.state.documents.get(owner, draft)
    profile = CareerProfile.model_validate_json(saved["career_snapshot_json"])
    extra = Achievement(text="Built a database debugging tool.")
    profile.blocks[0].bullets.append(extra)
    draft = app.state.documents.create(owner, json.loads(saved["job_snapshot_json"]), profile, "A4")

    class RefiningWriter(Writer):
        async def complete(self, provider, api_key, model, instruction, payload, schema):
            output = json.loads(
                await super().complete(provider, api_key, model, instruction, payload, schema)
            )
            if self.calls > 1 and refinement == "overflows":
                output["summary"] = "Reliable production database and tooling experience. " * 28
                output["achievements"][0]["text"] *= 45
                output["achievements"].append({"source_id": extra.id, "text": extra.text * 60})
            return json.dumps(output)

    writer = RefiningWriter(source)
    generation = Generation(app.state.documents, app.state.career, writer)

    async def exercise():
        generation.start(owner, draft, 1, initial=True)
        await finish(generation)

    asyncio.run(exercise())
    assert writer.calls == 3
    result = app.state.documents.revision(owner, draft)
    assert render_document(result["resume_md"]).pages == 1
    assert result["resume_md"].count("Reduced processing time by 40% with Python.") == 1
    assert "uses only" in app.state.documents.runs(owner, draft)[0]["message"]


def test_edits_during_generation_survive_and_result_becomes_candidate(local):
    app, owner, draft, source = local

    async def exercise():
        release = asyncio.Event()
        generation = Generation(
            app.state.documents, app.state.career, Writer(source, release=release)
        )
        generation.start(owner, draft, 1, initial=True)
        await asyncio.sleep(0)
        with pytest.raises(Conflict):
            generation.start(owner, draft, 1)
        app.state.documents.save(
            owner, draft, 1, "# Sample Person\n\nMy human edit.", "My letter.", "A4"
        )
        release.set()
        await finish(generation)

    asyncio.run(exercise())
    assert "My human edit" in app.state.documents.revision(owner, draft)["resume_md"]
    run = app.state.documents.runs(owner, draft)[0]
    assert run["status"] == "ready" and run["candidate_revision"] == 3
    assert "40%" in app.state.documents.revision(owner, draft, 3)["resume_md"]


def test_fitting_is_reviewable_and_does_not_replace_manual_work(local):
    app, owner, draft, source = local
    generation = Generation(app.state.documents, app.state.career, Writer(source))
    before = app.state.documents.revision(owner, draft)

    async def exercise():
        generation.start(owner, draft, 1, "fit")
        await finish(generation)

    asyncio.run(exercise())
    assert app.state.documents.revision(owner, draft) == before
    assert app.state.documents.revision(owner, draft, 2)["kind"] == "fit"


@pytest.mark.parametrize("mode", ["malformed", "quota", "missing-key"])
def test_failed_generation_preserves_documents_and_redacts_errors(local, mode):
    app, owner, draft, source = local

    class QuotaError(Exception):
        code = 429

    if mode == "missing-key":
        app.state.career.set_preferences(owner, WritingSettings(), remove=True)
    writer = Writer(
        source,
        malformed=mode == "malformed",
        failure=QuotaError("synthetic-key PRIVATE") if mode == "quota" else None,
    )
    generation = Generation(app.state.documents, app.state.career, writer)
    before = app.state.documents.revision(owner, draft)

    async def exercise():
        generation.start(owner, draft, 1)
        await finish(generation)

    asyncio.run(exercise())
    result = app.state.documents.runs(owner, draft)[0]
    assert result["status"] == "failed"
    assert "synthetic-key" not in result["message"] and "PRIVATE" not in result["message"]
    assert app.state.documents.revision(owner, draft) == before
    assert writer.calls == (0 if mode == "missing-key" else 1)


def test_interrupted_runs_are_not_automatically_retried(local):
    app, owner, draft, _ = local
    app.state.documents.begin_run(owner, draft, 1, "generate", {})
    app.state.documents.recover_runs()
    assert app.state.documents.runs(owner, draft)[0]["status"] == "interrupted"


@pytest.mark.parametrize(
    "model,thinking_level",
    [
        ("gemini-3.8-flash", None),
        ("gemini-4-hydrogen", "low"),
        ("gemini-4-neon", "low"),
        ("gemini-4-carbon", "low"),
        ("gemini-4-argon", "low"),
        ("gemini-3.5-flash-lite", "minimal"),
    ],
)
def test_gemini_adapter_uses_stateless_requests_without_key_in_payload(
    monkeypatch, model, thinking_level
):
    from types import SimpleNamespace

    from remotefit.documents.gemini import GeminiWriter

    captured = {}

    class AsyncClient:
        def __init__(self):
            self.interactions = self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(output_text='{"ok":true}')

    class Client:
        def __init__(self, **kwargs):
            self.aio = AsyncClient()

        def close(self):
            pass

    monkeypatch.setattr("remotefit.documents.gemini.genai.Client", Client)
    result = asyncio.run(
        GeminiWriter().complete(
            "private-key",
            model,
            "Write factually.",
            {"job": "A synthetic role"},
            TailoredApplication,
        )
    )
    assert result == '{"ok":true}'
    assert captured["model"] == model
    assert captured["generation_config"].get("thinking_level") == thinking_level
    assert captured["store"] is False
    assert "previous_interaction_id" not in captured
    assert "private-key" not in json.dumps(captured)


def test_job_generate_uses_full_stored_description_and_does_not_mark_applied(local):
    import time

    from fastapi.testclient import TestClient
    from selectolax.lexbor import LexborHTMLParser
    from sqlalchemy import func, select

    from remotefit.store.models import applications, companies, jobs

    app, owner, _, source = local
    full = "Full original description. " * 200
    with app.state.engine.begin() as conn:
        conn.execute(companies.insert().values(id=1, name="Acme", slug="acme", first_seen_at="now"))
        conn.execute(
            jobs.insert().values(
                id=1,
                company_id=1,
                source="lever",
                external_id="1",
                title="Engineer",
                url="https://example.org/job",
                description_text=full,
                first_seen_at="now",
                last_seen_at="now",
                content_hash="one",
            )
        )

    class CaptureWriter(Writer):
        async def complete(self, provider, api_key, model, instruction, payload, schema):
            assert payload["job"]["description"] == full
            return await super().complete(provider, api_key, model, instruction, payload, schema)

    app.state.generation.writer = CaptureWriter(source)
    with TestClient(app, base_url="http://localhost:8000") as client:
        node = LexborHTMLParser(client.get("/jobs/1").text).css_first('input[name="csrf_token"]')
        assert node is not None
        response = client.post(
            "/jobs/1/application",
            data={"csrf_token": node.attributes["value"]},
            headers={"Origin": "http://localhost:8000"},
        )
        assert response.status_code == 200
        newest = app.state.documents.list(owner)[0]
        run = {}
        for _ in range(50):
            run = app.state.documents.runs(owner, newest["id"])[0]
            if run["status"] in {"ready", "failed"}:
                break
            time.sleep(0.05)
        assert run["status"] == "ready", run
        assert client.get(f"/applications/{newest['id']}/generation-status").status_code == 200
        with app.state.engine.connect() as conn:
            assert conn.execute(select(func.count()).select_from(applications)).scalar_one() == 0


@pytest.mark.parametrize("bad", ["unknown-source", "invented-metric"])
def test_unknown_sources_and_invented_metrics_are_rejected(local, bad):
    app, owner, draft, source = local

    class InvalidWriter(Writer):
        async def complete(self, provider, api_key, model, instruction, payload, schema):
            output = json.loads(
                await super().complete(provider, api_key, model, instruction, payload, schema)
            )
            if bad == "unknown-source":
                output["achievements"][0]["source_id"] = "not-in-the-bank"
            else:
                output["achievements"][0]["text"] = "Reduced processing time by 999%."
            return json.dumps(output)

    generation = Generation(app.state.documents, app.state.career, InvalidWriter(source))

    async def exercise():
        generation.start(owner, draft, 1)
        await finish(generation)

    asyncio.run(exercise())
    run = app.state.documents.runs(owner, draft)[0]
    assert run["status"] == "failed"
    assert ("numeric claim" if bad == "invented-metric" else "missing or excluded") in run[
        "message"
    ]
    assert app.state.documents.revision(owner, draft)["number"] == 1


def test_one_page_fitting_budget_is_bounded_and_remaining_overflow_is_visible(local):
    app, owner, draft, source = local

    saved = app.state.documents.get(owner, draft)
    profile = CareerProfile.model_validate_json(saved["career_snapshot_json"])
    second = Achievement(text="Built reliable production services.")
    profile.blocks[0].bullets.append(second)
    draft = app.state.documents.create(owner, json.loads(saved["job_snapshot_json"]), profile, "A4")

    class LongWriter(Writer):
        async def complete(self, provider, api_key, model, instruction, payload, schema):
            output = json.loads(
                await super().complete(provider, api_key, model, instruction, payload, schema)
            )
            output["summary"] = "Practical backend systems engineering experience. " * 30
            output["achievements"][0]["text"] = (
                "Built reliable production systems and improved performance. " * 45
            )
            output["achievements"].append(
                {"source_id": second.id, "text": output["achievements"][0]["text"]}
            )
            return json.dumps(output)

    writer = LongWriter(source)
    generation = Generation(app.state.documents, app.state.career, writer)

    async def exercise():
        generation.start(owner, draft, 1)
        await finish(generation)

    asyncio.run(exercise())
    assert writer.calls == 3
    run = app.state.documents.runs(owner, draft)[0]
    assert run["status"] == "ready" and "still needs shortening" in run["message"]


@pytest.mark.parametrize(
    "failure", ["overloaded", "timeout", "bad-request", "empty-response", "incomplete-response"]
)
def test_generation_reports_real_sdk_provider_failures_safely(local, monkeypatch, failure):
    import httpx
    from google import genai

    app, owner, draft, _ = local
    calls = []
    real_client = genai.Client

    def respond(request):
        calls.append(request)
        if failure == "timeout":
            raise httpx.ReadTimeout("synthetic-key PRIVATE_CAREER_TEXT", request=request)
        if failure == "bad-request":
            return httpx.Response(
                400,
                json={
                    "error": {
                        "code": "invalid_argument",
                        "message": "Invalid thinking_level. synthetic-key PRIVATE_CAREER_TEXT",
                    }
                },
            )
        if failure == "empty-response":
            return httpx.Response(200, json={"status": "completed"})
        if failure == "incomplete-response":
            return httpx.Response(200, json={"status": "requires_continuation"})
        return httpx.Response(
            503,
            json={
                "error": {
                    "code": "service_unavailable",
                    "message": (
                        "The model is experiencing high demand. synthetic-key PRIVATE_CAREER_TEXT"
                    ),
                }
            },
            headers={"retry-after": "20"},
        )

    def client_factory(**kwargs):
        options = kwargs["http_options"].model_copy(
            update={"httpx_async_client": httpx.AsyncClient(transport=httpx.MockTransport(respond))}
        )
        return real_client(api_key=kwargs["api_key"], http_options=options)

    monkeypatch.setattr("remotefit.documents.gemini.genai.Client", client_factory)
    generation = app.state.generation

    async def exercise():
        generation.start(owner, draft, 1)
        await finish(generation)

    asyncio.run(exercise())
    run = app.state.documents.runs(owner, draft)[0]
    assert run["status"] == "failed"
    assert len(calls) == 1
    message = run["message"]
    assert "gemini-4-hydrogen" in message
    if failure == "overloaded":
        assert "503" in message and "high demand" in message.lower()
    elif failure == "timeout":
        assert "timed out" in message.lower() and "60" in message
    elif failure == "bad-request":
        assert "400" in message and "thinking_level" in message
    elif failure == "empty-response":
        assert "no document text" in message
    else:
        assert "stopped before completing" in message
    assert "synthetic-key" not in message and "PRIVATE_CAREER_TEXT" not in message
    assert app.state.documents.revision(owner, draft)["number"] == 1


@pytest.mark.parametrize(
    ("provider_name", "model", "key", "url"),
    [
        (
            "groq",
            "openai/gpt-oss-20b",
            "synthetic-groq",
            "https://api.groq.com/openai/v1/chat/completions",
        ),
        ("lm_studio", "google/gemma-2-2b-it", "", "http://127.0.0.1:1234/v1/chat/completions"),
        (
            "lm_studio",
            "user/gemma:2",
            "synthetic-local",
            "http://127.0.0.1:1234/v1/chat/completions",
        ),
    ],
)
def test_provider_snapshot_controls_generation_even_after_settings_switch(
    local, respx_mock, provider_name, model, key, url
):
    import httpx
    from sqlalchemy import select

    from remotefit.career.models import Provider
    from remotefit.store.models import document_runs

    app, owner, draft, source = local
    provider = Provider(provider_name)
    settings = WritingSettings(
        provider=provider, groq_model="openai/gpt-oss-20b", lm_studio_model=model
    )
    app.state.career.set_preferences(owner, settings, key)
    generation = app.state.generation
    fake = Writer(source)
    schemas = []

    async def respond(request):
        assert request.headers.get("Authorization") == (f"Bearer {key}" if key else None)
        body = json.loads(request.content)
        assert body["model"] == model
        assert "synthetic-" not in request.content.decode()
        assert body["response_format"]["type"] == "json_schema"
        schema_name = body["response_format"]["json_schema"]["name"]
        schemas.append(schema_name)
        schema = TailoredApplication if schema_name == "TailoredApplication" else FitProposal
        instruction = INSTRUCTION if schema is TailoredApplication else FIT_INSTRUCTION
        if model == "google/gemma-2-2b-it":
            (user,) = body["messages"]
            assert user["role"] == "user" and user["content"].startswith(instruction)
            payload = json.loads(user["content"].removeprefix(instruction))
        else:
            system, user = body["messages"]
            assert system == {"role": "system", "content": instruction}
            payload = json.loads(user["content"])
        content = await fake.complete(provider, key, model, instruction, payload, schema)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
        )

    endpoint = respx_mock.post(url).mock(side_effect=respond)

    async def exercise():
        for mode in ("generate", "fit"):
            app.state.career.set_preferences(owner, settings)
            generation.start(
                owner, draft, app.state.documents.revision(owner, draft)["number"], mode
            )
            app.state.career.set_preferences(owner, WritingSettings())
            await finish(generation)
            run = app.state.documents.runs(owner, draft)[0]
            assert run["status"] == "ready", run["message"]
            with app.state.engine.connect() as conn:
                saved = conn.scalar(
                    select(document_runs.c.snapshot_json).where(document_runs.c.id == run["id"])
                )
            snapshot = json.loads(saved)
            assert snapshot["provider"] == provider and snapshot["model"] == model
            assert "synthetic-" not in saved

    asyncio.run(exercise())
    assert endpoint.called and {"FitProposal", "TailoredApplication"} == set(schemas)


@pytest.mark.parametrize(("indices", "include_skill"), [([0, 1, 0, -1], True), ([1], False)])
def test_generation_keeps_only_skill_rows_selected_from_snapshot(local, indices, include_skill):
    app, owner, draft, source = local

    class SkillWriter(Writer):
        async def complete(self, provider, api_key, model, instruction, payload, schema):
            assert payload["skills"] == [{"index": 0, "text": "Python, SQL"}]
            raw = await super().complete(provider, api_key, model, instruction, payload, schema)
            return json.dumps({**json.loads(raw), "skill_indices": indices})

    generation = Generation(app.state.documents, app.state.career, SkillWriter(source))

    async def exercise():
        generation.start(owner, draft, 1, initial=True)
        await finish(generation)

    asyncio.run(exercise())
    run = app.state.documents.runs(owner, draft)[0]
    assert run["status"] == "ready", run["message"]
    assert "Unmatched skill selections were omitted" in run["message"]
    revision = app.state.documents.revision(owner, draft)
    assert revision["resume_md"].count("- Python, SQL") == int(include_skill)
    assert "Reduced processing time by 40%" in revision["resume_md"] and revision["cover_md"]
