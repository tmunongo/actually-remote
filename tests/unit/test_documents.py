import io
import zipfile
from typing import cast

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from pypdf.generic import DictionaryObject
from selectolax.lexbor import LexborHTMLParser, LexborNode

from remotefit.career.importing import parse_resume
from remotefit.career.models import Achievement, CareerBlock, CareerProfile
from remotefit.career.store import Conflict
from remotefit.documents.composing import compose_resume
from remotefit.documents.rendering import render_document
from remotefit.settings import Settings
from remotefit.store.migrate import migrate
from remotefit.web.app import create_app


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/documents.db")
    migrate()
    app = create_app(Settings())
    owner = app.state.workspace.owner().id
    profile = CareerProfile(
        name="Zoë Example",
        contacts=["<zoe@example.org>"],
        summary="A software engineer.",
        blocks=[
            CareerBlock(
                heading="Engineer, Acme",
                dates="2023 -- Present",
                bullets=[Achievement(text="Built a reliable API.")],
            )
        ],
        skills=["Python, SQL"],
    )
    app.state.career.save(owner, profile, 0)
    draft = app.state.documents.create(
        owner,
        {"company": "Acme", "title": "Engineer", "description": "Build reliable APIs."},
        profile,
        "A4",
    )
    return app, owner, draft


@pytest.mark.parametrize("paper", ["A4", "Letter"])
def test_real_pdf_pages_unicode_links_and_paper(paper):
    result = render_document(
        "# Zoë Example\n\n- <zoe@example.org>\n\n## Experience\n\n- Built reliable APIs with [Python](https://python.org).",
        paper,
    )
    pdf = PdfReader(io.BytesIO(result.pdf))
    assert len(pdf.pages) == result.pages == 1
    resources = cast(DictionaryObject, pdf.pages[0]["/Resources"])
    font_dictionary = cast(DictionaryObject, resources["/Font"])
    fonts = [
        str(cast(DictionaryObject, value.get_object()).get("/BaseFont"))
        for value in font_dictionary.values()
    ]
    assert fonts and all("Resume" in name for name in fonts)
    text = pdf.pages[0].extract_text()
    assert "zoë" in text.casefold() and "Built reliable APIs" in text
    width = float(pdf.pages[0].mediabox.width)
    assert abs(width - (595.28 if paper == "A4" else 612)) < 1
    assert any(
        a.get_object().get("/A", {}).get("/URI") == "https://python.org"
        for a in pdf.pages[0].get("/Annots", [])
    )


@pytest.mark.parametrize("paper", ["A4", "Letter"])
def test_pdf_measures_used_printable_height_separately_from_page_count(paper):
    sparse = render_document("# Example Candidate\n\n## Skills\n\n- Python, SQL", paper)
    substantial = render_document(
        "# Example Candidate\n\n## Experience\n\n"
        + "\n".join(f"- Built reliable production service {i}." for i in range(32)),
        paper,
    )
    assert sparse.pages == substantial.pages == 1
    assert 0 < sparse.page_fill[0] < 0.2
    assert 0.5 < substantial.page_fill[0] < 1


def test_project_name_and_headline_in_base_and_tailored_resumes():
    profile = parse_resume(
        "# Example\n\n## Projects\n\n### 1. RivalSpy\n\n- Shipped a dashboard.\n\n"
        "### 2) 2048\n\n- Built a game."
    )
    rivalspy, game = profile.blocks
    rivalspy.headline = "A Django companion for fantasy teams & leagues."
    for selection in (None, {b.id: b.text for project in profile.blocks for b in project.bullets}):
        resume = compose_resume(profile, selection)
        imported = parse_resume(resume)
        assert [p.heading for p in imported.blocks] == ["RivalSpy", "2048"]
        assert [p.headline for p in imported.blocks] == [rivalspy.headline, ""]
        assert imported.blocks[0].bullets[0].text == rivalspy.bullets[0].text
        pdf = PdfReader(io.BytesIO(render_document(resume).pdf)).pages[0].extract_text()
        assert "1. RivalSpy" not in pdf and "2) 2048" not in pdf
        assert pdf.index("RivalSpy") < pdf.index(rivalspy.headline) < pdf.index("Shipped")
    selected = compose_resume(profile, {game.bullets[0].id: game.bullets[0].text})
    assert "2048" in selected and rivalspy.headline not in selected


def test_overflow_is_measured_and_unsafe_markdown_cannot_inject_resources():
    text = (
        "# Name\n\n<script>secret-script</script>\n\n![image](file:///etc/passwd)\n\n[unsafe](javascript:alert(1))\n\n"
        + "\n".join(
            f"- Achievement number {i}: built a reliable service for a demanding team."
            for i in range(100)
        )
    )
    result = render_document(text)
    pdf = PdfReader(io.BytesIO(result.pdf))
    assert len(pdf.pages) == result.pages > 1
    assert len(result.page_fill) == result.pages
    assert all(0 < used <= 1 for used in result.page_fill)
    content = "".join(p.extract_text() for p in pdf.pages)
    assert "secret-script" not in content and "root:" not in content
    for page in pdf.pages:
        assert all(
            not str(a.get_object().get("/A", {}).get("/URI", "")).startswith(
                ("file:", "javascript:")
            )
            for a in page.get("/Annots", [])
        )


def test_revisions_preserve_edits_and_snapshots_and_reject_stale_save(local):
    app, owner, draft = local
    store = app.state.documents
    first = store.revision(owner, draft)
    number = store.save(owner, draft, 1, first["resume_md"] + "\nMy edit.", "My letter.", "Letter")
    assert number == 2 and store.revision(owner, draft, 1) == first
    with pytest.raises(Conflict):
        store.save(owner, draft, 1, "stale", "stale", "A4")
    assert store.revision(owner, draft)["cover_md"] == "My letter."
    with pytest.raises(LookupError):
        store.get(owner + 100, draft)


def test_editor_exposes_all_versions_and_opens_both_historical_documents(local):
    def node(tree: LexborHTMLParser | LexborNode, selector: str):
        result = tree.css_first(selector)
        assert result is not None, selector
        return result

    app, owner, draft = local
    store = app.state.documents
    store.save(owner, draft, 1, "# Generated résumé", "Generated letter", "A4", kind="generate")
    store.save(owner, draft, 2, "# Edited résumé", "Edited letter", "Letter")
    store.save(
        owner, draft, 3, "# Fitted résumé", "Fitted letter", "A4", kind="fit", candidate=True
    )
    with TestClient(app, base_url="http://localhost:8000") as client:
        page = client.get(f"/applications/{draft}")
        assert page.status_code == 200
        tree = LexborHTMLParser(page.text)
        chooser = tree.css_first(
            f'form[action="/applications/{draft}"][method="get"] select[name="revision"]'
        )
        assert chooser is not None, "Version history must be visible beside the documents"
        assert node(chooser, "option[selected]").attributes["value"] == "3"
        assert [o.attributes["value"] for o in chooser.css("option")] == ["4", "3", "2", "1"]
        assert "Current" in node(chooser, 'option[value="3"]').text()
        assert "Generated" in node(chooser, 'option[value="2"]').text()
        assert "Fit to one page" in node(chooser, 'option[value="4"]').text()

        for number, resume, cover in (
            (2, "# Generated résumé", "Generated letter"),
            (4, "# Fitted résumé", "Fitted letter"),
        ):
            historical = client.get(f"/applications/{draft}", params={"revision": number})
            assert historical.status_code == 200
            document = LexborHTMLParser(historical.text)
            assert node(document, 'select[name="revision"] option[selected]').attributes[
                "value"
            ] == str(number)
            assert node(document, "#resume-markdown[readonly]").text() == resume
            assert node(document, "#cover-markdown[readonly]").text() == cover
            for export in document.css("[data-export]"):
                assert f"revision={number}" in (export.attributes["href"] or "")
            assert f"revision={number}&preview=1" in (
                node(document, "#document-preview").attributes["src"] or ""
            )
            assert document.css_first(f'form[action="/applications/{draft}/restore/{number}"]')

        assert store.get(owner, draft)["current_revision"] == 3
        assert client.get(f"/applications/{draft}?revision=999").status_code == 404

        store.save(owner, draft, 3, "# Latest résumé", "Latest letter", "A4")
        refreshed = client.get(f"/applications/{draft}/history?revision=5")
        assert refreshed.status_code == 200
        history = LexborHTMLParser(refreshed.text)
        assert node(history, "#version-history").attributes["data-latest-revision"] == "5"
        assert node(history, "option[selected]").attributes["value"] == "5"
        assert len(history.css("option")) == 5
        assert client.get(f"/applications/{draft}/history?revision=999").status_code == 404


@pytest.mark.parametrize("status", ["queued", "running", "ready", "failed", "interrupted"])
def test_generation_status_replaces_old_errors_on_page_and_poll(local, status):
    app, owner, draft = local
    store = app.state.documents
    with TestClient(app, base_url="http://localhost:8000") as client:
        for message in ("First old failure", "Second old failure"):
            run = store.begin_run(owner, draft, 1, "generate", {})
            store.update_run(run, "failed", message=message)
        latest = store.begin_run(owner, draft, 1, "generate", {})
        store.update_run(latest, status, message="Latest attempt")
        for suffix in ("", "/generation-status"):
            response = client.get(f"/applications/{draft}{suffix}")
            assert response.status_code == 200
            panel = LexborHTMLParser(response.text).css_first("#generation-status")
            assert panel is not None
            assert "old failure" not in panel.text()
            assert panel.text().count("Generation ·") == 1
            assert f"Generation · {status.capitalize()}" in panel.text()
            assert bool(panel.attributes.get("hx-trigger")) == (status in {"queued", "running"})
            if not suffix:
                buttons = LexborHTMLParser(response.text).css("[data-run-form] button")
                assert len(buttons) >= 2
                assert all(
                    ("disabled" in button.attributes) == (status in {"queued", "running"})
                    for button in buttons
                ), "Generation controls must stay disabled while an application is generating"
        assert len(store.runs(owner, draft)) == 3


@pytest.mark.parametrize("suffix", ["", "/generation-status"])
def test_ready_run_reports_its_saved_revision_when_generation_finishes_during_request(
    local, monkeypatch, suffix
):
    app, owner, draft = local
    store = app.state.documents
    read_runs = store.runs
    with TestClient(app, base_url="http://localhost:8000") as client:
        run = store.begin_run(owner, draft, 1, "generate", {})

        def finish_then_read_runs(owner_id, draft_id):
            number = store.save(
                owner_id, draft_id, 1, "# Generated résumé", "", "A4", kind="generate"
            )
            store.update_run(run, "ready", candidate=number)
            return read_runs(owner_id, draft_id)

        monkeypatch.setattr(store, "runs", finish_then_read_runs)
        response = client.get(f"/applications/{draft}{suffix}")
        assert response.status_code == 200
        tree = LexborHTMLParser(response.text)
        assert tree.css_first('#generation-status[data-running="false"][data-current-revision="2"]')
        if not suffix:
            resume = tree.css_first("#resume-markdown")
            assert resume is not None and resume.text() == "# Generated résumé"


def test_native_editor_exports_matching_revision_and_explicit_overflow(local):
    app, owner, draft = local
    with TestClient(app, base_url="http://localhost:8000") as client:
        page = client.get(f"/applications/{draft}")
        assert page.status_code == 200 and "1 page" in page.text
        tree = LexborHTMLParser(page.text)
        status = tree.css_first("#page-status.notice")
        assert status is not None and "uses only" in status.text()
        layout = client.get(f"/applications/{draft}/page-count?revision=1").json()
        assert layout["underfilled"] is True and 0 < layout["page_fill"] < 0.85
        node = tree.css_first('input[name="csrf_token"]')
        assert node is not None
        response = client.post(
            f"/applications/{draft}/save",
            data={
                "csrf_token": node.attributes["value"],
                "revision": "1",
                "resume_md": "# Zoë Example\n\nMy human edit.",
                "cover_md": "# Zoë Example\n\nMy letter.",
                "paper": "A4",
            },
            headers={"Origin": "http://localhost:8000", "Accept": "application/json"},
        )
        assert response.json()["revision"] == 2
        exported = client.get(f"/applications/{draft}/resume.pdf?revision=2")
        assert exported.status_code == 200
        assert "My human edit" in PdfReader(io.BytesIO(exported.content)).pages[0].extract_text()
        assert "frame-ancestors 'self'" in exported.headers["Content-Security-Policy"]
        both = client.get(f"/applications/{draft}/download.zip?revision=1")
        with zipfile.ZipFile(io.BytesIO(both.content)) as archive:
            assert set(archive.namelist()) == {"resume.pdf", "cover_letter.pdf"}
            assert (
                "reliable API"
                in PdfReader(io.BytesIO(archive.read("resume.pdf"))).pages[0].extract_text()
            )
        long = "# Name\n\n" + "\n".join(
            "- A long achievement about building reliable services for real teams."
            for _ in range(100)
        )
        app.state.documents.save(owner, draft, 2, long, "Letter", "A4")
        assert client.get(f"/applications/{draft}/resume.pdf").status_code == 409
        assert client.get(f"/applications/{draft}/resume.pdf?allow_overflow=1").status_code == 200
