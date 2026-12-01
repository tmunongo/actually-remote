import stat

import pytest
from fastapi.testclient import TestClient
from selectolax.lexbor import LexborHTMLParser

from remotefit.career.importing import import_career
from remotefit.career.models import CareerProfile, WritingSettings
from remotefit.career.store import CareerStore, Conflict
from remotefit.settings import Settings
from remotefit.store.migrate import migrate
from remotefit.web.app import create_app

BASE_RESUME = """# Sample Person
- <sample@example.org>
A backend engineer.
## Experience
### <span>Engineer, Acme</span> <span>2023 -- Present</span>
- Built a useful API.
## Education
### <span>Example College</span> <span>2018 -- 2022</span>
- Computer Science.
## Skills
- Python, Go
"""
BANK = """## 1. Acme | SaaS
* **Tenure:** 2022 -- Present
### Core achievements
#### Backend
- Reduced processing time by 40%.
- Built a useful API.
"""


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/career.db")
    migrate()
    app = create_app(Settings())
    owner = app.state.workspace.owner().id
    return app, owner


def test_import_preserves_facts_expands_bank_and_flags_conflicting_dates():
    proposal = import_career(BASE_RESUME, BANK)
    profile = CareerProfile.model_validate(proposal["profile"])
    assert profile.name == "Sample Person"
    assert profile.blocks[0].dates == "2023 -- Present"
    assert [b.text for b in profile.blocks[0].bullets] == [
        "Built a useful API.",
        "Reduced processing time by 40%.",
    ]
    assert "2022 -- Present" in proposal["warnings"][0]
    assert profile.blocks[0].bullets[1].tags == ["Backend"]


def test_review_does_not_activate_until_saved_and_stale_writes_are_rejected(local):
    app, owner = local
    store = app.state.career
    proposal = import_career(BASE_RESUME, BANK)
    store.stage(owner, proposal)
    profile, revision, pending = store.get(owner)
    assert not profile.name and revision == 1 and pending
    store.save(
        owner, CareerProfile.model_validate(pending["profile"]), revision, accept_import=True
    )
    assert store.get(owner)[0].name == "Sample Person" and store.get(owner)[2] is None
    with pytest.raises(Conflict):
        store.save(owner, CareerProfile(name="Stale"), revision)


def test_encrypted_key_restart_removal_and_missing_local_key(local):
    app, owner = local
    store = app.state.career
    store.set_preferences(owner, WritingSettings(), "synthetic-private-key")
    assert stat.S_IMODE(store.key_path.stat().st_mode) == 0o600
    other = CareerStore(app.state.engine)
    assert other.api_key(owner) == "synthetic-private-key"
    with TestClient(app, base_url="http://localhost:8000") as client:
        assert "synthetic-private-key" not in client.get("/settings").text
        assert "synthetic-private-key" not in client.get("/profile/export").text
        assert "key_ciphertext" not in client.get("/profile/export").text
    store.key_path.unlink()
    with pytest.raises(ValueError, match="missing"):
        store.api_key(owner)
    store.set_preferences(owner, WritingSettings(), remove=True)
    assert not store.preferences(owner)[1]


def test_career_review_and_settings_native_form_flow(local):
    app, _ = local
    with TestClient(app, base_url="http://localhost:8000") as client:
        tree = LexborHTMLParser(client.get("/career").text)
        node = tree.css_first('input[name="csrf_token"]')
        assert node is not None
        token = node.attributes["value"]
        headers = {"Origin": "http://localhost:8000"}
        response = client.post(
            "/career/import",
            data={"csrf_token": token, "base": BASE_RESUME, "bank": BANK},
            headers=headers,
        )
        assert response.status_code == 200 and "Review your import" in response.text
        assert "Base dates retained" in response.text
        response = client.post(
            "/settings",
            data={
                "csrf_token": token,
                "paper": "A4",
                "model": "gemini-3.8-flash",
                "guidance": "Write simply.",
                "api_key": "synthetic-key",
            },
            headers=headers,
        )
        assert response.status_code == 200 and "Settings saved" in response.text
        assert "synthetic-key" not in response.text


def test_base_resume_remains_short_while_bank_is_available_for_tailoring():
    from remotefit.documents.composing import compose_resume

    profile = CareerProfile.model_validate(import_career(BASE_RESUME, BANK)["profile"])
    base = compose_resume(profile)
    assert "Built a useful API" in base
    assert "40%" not in base
    source = profile.blocks[0].bullets[1]
    tailored = compose_resume(profile, {source.id: source.text})
    assert "40%" in tailored and "Example College" in tailored


def test_new_import_invalidates_an_older_review_form(local):
    app, owner = local
    store = app.state.career
    proposal = import_career(BASE_RESUME, BANK)
    store.stage(owner, proposal)
    _, old, _ = store.get(owner)
    store.stage(owner, proposal)
    with pytest.raises(Conflict):
        store.save(
            owner, CareerProfile.model_validate(proposal["profile"]), old, accept_import=True
        )


def test_import_keeps_wrapped_achievement_text():
    source = BASE_RESUME.replace(
        "- Built a useful API.", "- Built a useful API\n  with careful error handling."
    )
    profile = CareerProfile.model_validate(import_career(source, "")["profile"])
    assert profile.blocks[0].bullets[0].text == "Built a useful API with careful error handling."


def test_model_dropdown_offers_current_text_models_and_persists_selection(local):
    app, owner = local
    with TestClient(app, base_url="http://localhost:8000") as client:
        page = client.get("/settings")
        tree = LexborHTMLParser(page.text)
        select = tree.css_first('select[name="model"]')
        assert select is not None
        options = {node.attributes["value"] for node in select.css("option")}
        assert {
            "gemini-4-hydrogen",
            "gemini-4-neon",
            "gemini-4-carbon",
            "gemini-4-argon",
            "gemini-3.5-flash-lite",
        } <= options
        assert "gemini-embedding-2" not in options
        selected = select.css_first("option[selected]")
        assert selected is not None and selected.attributes["value"] == "gemini-4-hydrogen"
        token = tree.css_first('input[name="csrf_token"]')
        assert token is not None
        response = client.post(
            "/settings",
            data={
                "csrf_token": token.attributes["value"],
                "model": "gemini-4-neon",
                "paper": "A4",
                "guidance": "Keep my voice.",
            },
            headers={"Origin": "http://localhost:8000"},
        )
        assert response.status_code == 200
        assert app.state.career.preferences(owner)[0].model == "gemini-4-neon"
        saved = LexborHTMLParser(client.get("/settings").text).css_first("#model option[selected]")
        assert saved is not None and saved.attributes["value"] == "gemini-4-neon"


def test_model_dropdown_preserves_older_saved_models_and_the_api_key(local):
    app, owner = local
    app.state.career.set_preferences(
        owner, WritingSettings(model="gemini-previous-text-model"), "synthetic-key"
    )
    with TestClient(app, base_url="http://localhost:8000") as client:
        tree = LexborHTMLParser(client.get("/settings").text)
        selected = tree.css_first("#model option[selected]")
        assert selected is not None and selected.attributes["value"] == "gemini-previous-text-model"
        assert tree.css_first('#model optgroup[label="Previously saved"]') is not None
        token = tree.css_first('input[name="csrf_token"]')
        assert token is not None
        response = client.post(
            "/settings",
            data={
                "csrf_token": token.attributes["value"],
                "model": "gemini-previous-text-model",
                "paper": "Letter",
                "guidance": "Write clearly.",
            },
            headers={"Origin": "http://localhost:8000"},
        )
        assert response.status_code == 200
        settings, has_key = app.state.career.preferences(owner)
        assert settings.model == "gemini-previous-text-model" and has_key
        assert app.state.career.api_key(owner) == "synthetic-key"


def test_model_dropdown_rejects_unlisted_choices_without_modifying_settings(local):
    app, owner = local
    app.state.career.set_preferences(
        owner, WritingSettings(model="gemini-3.8-flash"), "synthetic-key"
    )
    with TestClient(app, base_url="http://localhost:8000") as client:
        tree = LexborHTMLParser(client.get("/settings").text)
        token = tree.css_first('input[name="csrf_token"]')
        assert token is not None
        response = client.post(
            "/settings",
            data={
                "csrf_token": token.attributes["value"],
                "model": "gemini-embedding-2",
                "paper": "A4",
                "guidance": "Changed",
                "remove_key": "on",
            },
            headers={"Origin": "http://localhost:8000"},
        )
        assert response.status_code == 422 and "Choose a model" in response.text
        settings, has_key = app.state.career.preferences(owner)
        assert settings.model == "gemini-3.8-flash" and has_key


def test_switching_providers_keeps_each_model_and_key_separate(local):
    from remotefit.career.models import Provider

    app, owner = local
    store = app.state.career
    store.set_preferences(owner, WritingSettings(model="gemini-3.8-flash"), "original-google-key")
    with TestClient(app, base_url="http://localhost:8000") as client:
        tree = LexborHTMLParser(client.get("/settings").text)
        token = tree.css_first('input[name="csrf_token"]')
        assert token is not None

        def save(provider, **fields):
            return client.post(
                "/settings",
                headers={"Origin": "http://localhost:8000"},
                data={
                    "csrf_token": token.attributes["value"],
                    "provider": provider,
                    "paper": "A4",
                    "guidance": "Use plain language.",
                    **fields,
                },
            )

        result = save(
            "groq",
            groq_model="openai/gpt-oss-20b",
            groq_api_key="new-groq-key",
            api_key="ignored-gemini-input",
            remove_key="on",
        )
        assert result.status_code == 200
        assert store.preferences(owner)[0].selected_model == "openai/gpt-oss-20b"
        assert store.api_key(owner, Provider.GEMINI) == "original-google-key"
        assert store.api_key(owner, Provider.GROQ) == "new-groq-key"
        assert save("lm_studio", lm_studio_model="").status_code == 422
        assert store.preferences(owner)[0].provider == Provider.GROQ
        model = "google/gemma-4-e4b:2"
        assert save("lm_studio", lm_studio_model=model).status_code == 200
        assert store.api_key(owner, Provider.LM_STUDIO) == ""
        assert (
            save("lm_studio", lm_studio_model=model, lm_studio_api_key="local-token").status_code
            == 200
        )
        assert store.api_key(owner, Provider.LM_STUDIO) == "local-token"
        for page in (client.get("/profile/export"), client.get("/settings")):
            assert not any(
                secret in page.text
                for secret in ("original-google-key", "new-groq-key", "local-token")
            )
        assert "ciphertext" not in client.get("/profile/export").text
        assert (
            save("groq", groq_model="openai/gpt-oss-20b", groq_remove_key="on").status_code == 200
        )
        prefs, keys = CareerStore(app.state.engine).preferences(owner)
        assert prefs.lm_studio_model == model and prefs.model == "gemini-3.8-flash"
        assert keys == {Provider.LM_STUDIO, Provider.GEMINI}
        with pytest.raises(ValueError, match="Groq API key"):
            store.api_key(owner, Provider.GROQ)
