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
