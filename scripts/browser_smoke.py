"""Offline local-workspace browser acceptance; synthetic data and a fake writer."""

import argparse
import asyncio
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qs

import httpx
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader

from remotefit.documents.writing import FitProposal
from remotefit.domain.matching import MatchRating
from remotefit.settings import Settings
from remotefit.store.database import build_engine
from remotefit.store.migrate import migrate
from remotefit.store.models import companies, jobs
from remotefit.web.app import create_app

ROOT = Path(__file__).parents[1]
BASE_RESUME = """# Browser Person
- <browser@example.org>
A backend engineer building reliable services.
## Experience
### <span>Engineer, Browser Co</span> <span>2023 -- Present</span>
- Built a useful API with Python.
## Education
### <span>Example College</span> <span>2018 -- 2022</span>
- Computer Science.
## Skills
- Python, SQL
"""
BANK = """## Browser Co
* **Tenure:** 2022 -- Present
### Core achievements
- Reduced processing time by 40% with Python.
"""


class SyntheticOverload(Exception):
    status_code = 503


class SyntheticWriter:
    def __init__(self):
        self.overload_reported = False

    async def complete(self, provider, api_key, model, instruction, payload, schema):
        if schema is MatchRating:
            gate = os.environ.get("BROWSER_MATCH_GATE")
            while gate and not Path(gate).exists():
                await asyncio.sleep(0.05)
            return json.dumps(
                {
                    "score": 84,
                    "summary": "Your Python API work fits the core responsibilities.",
                    "strengths": ["Relevant Python API delivery."],
                    "gaps": ["Distributed team experience is not evidenced."],
                }
            )
        if (
            payload.get("job", {}).get("title") == "Python Engineer 2"
            and not self.overload_reported
        ):
            self.overload_reported = True
            raise SyntheticOverload("synthetic-browser-key PRIVATE_CAREER_TEXT")
        if schema is FitProposal:
            gate = os.environ.get("BROWSER_GENERATION_GATE")
            while gate and not Path(gate).exists():
                await asyncio.sleep(0.05)
            return json.dumps(
                {
                    "resume_md": (
                        "# Browser Person\n\n- <browser@example.org>\n\n## Experience\n\n"
                        "### <span>Engineer, Browser Co</span> "
                        "<span>2023 -- Present</span>\n\n"
                        "- Reduced processing time by 40% with Python."
                    )
                }
            )
        achievement = next(a for a in payload["achievements"] if "40%" in a["text"])
        return json.dumps(
            {
                "summary": "A backend engineer building reliable services.",
                "skill_indices": [0],
                "achievements": [{"source_id": achievement["id"], "text": achievement["text"]}],
                "cover_body": (
                    "Dear Browser Co team,\n\nI build reliable Python services. "
                    "I reduced processing time by 40% and would bring this "
                    "practical experience to your team.\n\nBrowser Person"
                ),
            }
        )


def create_fixture_app():
    Settings.model_config["env_file"] = None
    app = create_app(Settings())
    app.state.generation.writer = SyntheticWriter()
    app.state.matching.writer = SyntheticWriter()

    async def refetch(*, force):
        from remotefit.store.catalog import begin_run, finish_run

        assert force
        run_id = begin_run(app.state.engine, "all")
        with app.state.engine.begin() as conn:
            conn.execute(
                jobs.update().where(jobs.c.id == 1).values(location_raw="Newly fetched location")
            )
        finish_run(app.state.engine, run_id, {"boards": 1})
        return 0

    app.state.refresh.fetch = refetch
    return app


def assert_document_tab_spacing(page):
    assert page.get_by_role("group", name="Document", exact=True).evaluate(
        """group => {
            const [resume, cover] = group.querySelectorAll('button');
            return cover.getBoundingClientRect().left - resume.getBoundingClientRect().right >= 8;
        }"""
    ), "Résumé and Cover letter buttons must have a visible gap"


def assert_save_keeps_position(page, button_name):
    button = page.get_by_role("button", name=button_name, exact=True)
    button.scroll_into_view_if_needed()
    before = page.evaluate("scrollY")
    assert before > 200
    button.click()
    expect(page.get_by_role("status", exact=True)).to_be_in_viewport()
    after = page.evaluate("scrollY")
    assert abs(after - before) <= 2, (button_name, before, after)


def assert_project_form(page):
    new = page.locator("#career-add")
    new.locator("summary").click()
    expect(new.get_by_role("textbox", name="Job title and employer")).to_be_visible()
    headline = new.get_by_label("Project headline (optional)")
    expect(headline).to_be_hidden()
    new.get_by_label("Section", exact=True).select_option("Projects")
    name = new.get_by_role("textbox", name="Project name", exact=True)
    expect(name).to_be_visible()
    name.fill("Example project")
    headline.fill("A Django companion for fantasy football.")
    new.get_by_label("Achievements, one per line").fill("Built a prototype.\nLaunched the app.")
    page.get_by_role("button", name="Save career", exact=True).click()

    project = page.locator(".career-block").filter(has_text="Example project")
    project.locator(":scope > summary").click()
    expect(project.get_by_role("textbox", name="Project name")).to_have_value("Example project")
    headline = project.get_by_label("Project headline (optional)")
    expect(headline).to_have_value("A Django companion for fantasy football.")
    section = project.get_by_label("Section", exact=True)
    section.select_option("Education")
    expect(headline).to_be_hidden()
    expect(project.get_by_role("textbox", name="Qualification or institution")).to_have_value(
        "Example project"
    )
    section.select_option("Projects")
    headline.fill("A Django app for tracking fantasy teams.")
    for index, text in enumerate(("Built a prototype.", "Launched the app."), 1):
        achievement = project.get_by_role("group", name=f"Achievement {index}", exact=True)
        expect(achievement.get_by_text("Description", exact=True)).to_be_visible()
        expect(achievement.get_by_role("textbox", name="Description")).to_have_value(text)
    second = project.get_by_role("group", name="Achievement 2", exact=True)
    second.get_by_label("Description", exact=True).fill("Shipped the mobile app.")
    second.get_by_label("Tags, separated by commas").fill("mobile")
    second.get_by_label("Include in the base résumé", exact=True).uncheck()
    extra = project.get_by_label("New achievements, one per line")
    expect(extra).to_be_hidden()
    project.get_by_text("Add achievements", exact=True).click()
    extra.fill("Published the docs.")
    page.get_by_role("button", name="Save career", exact=True).click()
    expect(second.get_by_label("Description", exact=True)).to_have_value("Shipped the mobile app.")
    expect(headline).to_have_value("A Django app for tracking fantasy teams.")
    expect(second.get_by_label("Tags, separated by commas")).to_have_value("mobile")
    expect(second.get_by_label("Include in the base résumé", exact=True)).not_to_be_checked()
    third = project.get_by_role("group", name="Achievement 3", exact=True)
    expect(third.get_by_label("Description")).to_have_value("Published the docs.")


def expect_stored_filters(page, expected):
    page.wait_for_function(
        """expected => {
            const stored = localStorage.getItem('actually-remote:filters:v1');
            if (!stored) return false;
            const query = new URLSearchParams(JSON.parse(stored));
            return Object.entries(expected).every(([name, values]) =>
                JSON.stringify(query.getAll(name)) === JSON.stringify(values));
        }""",
        arg=expected,
    )


def assert_browse_filters(page, base, browser):
    page.goto(base + "/?q=canonical&role=engineering&workplace=remote&days=90&sort=eligibility")
    page.get_by_role("link", name=re.compile("Search: canonical")).click()
    expect(page.get_by_role("link", name=re.compile("Search: canonical"))).to_have_count(0)
    expect(page.locator("#search")).to_have_value("")
    page.get_by_role("link", name=re.compile("Role: engineering")).click()
    expect(page.get_by_role("link", name=re.compile("Role: engineering"))).to_have_count(0)
    page.get_by_role("link", name=re.compile("Posted within: 90")).click()
    expect(page.locator("#days-filter")).to_have_value("0")
    expect_stored_filters(page, {"q": [], "role": [], "days": []})

    # A bare Jobs entry restores the last applied filters, without page/selection state.
    filtered = "/?q=canonical&role=engineering&role=data&workplace=remote&days=90&sort=eligibility"
    page.goto(base + filtered)
    page.get_by_role("link", name="Career", exact=True).click()
    page.get_by_role("link", name="Jobs", exact=True).click()
    expect(page.locator("#search")).to_have_value("canonical")
    expect(page.locator("#days-filter")).to_have_value("90")
    expect(page.get_by_role("link", name=re.compile("Role: engineering"))).to_have_count(1)
    expect(page.get_by_role("link", name=re.compile("Role: data"))).to_have_count(1)
    page.reload()
    expect(page.locator("#search")).to_have_value("canonical")
    another_tab = page.context.new_page()
    another_tab.goto(base)
    expect(another_tab.locator("#search")).to_have_value("canonical")
    expect(another_tab.locator("#days-filter")).to_have_value("90")
    another_tab.close()
    page.goto(base + "/?country=ZW")
    expect(page).to_have_url(re.compile("country=ZW"))
    expect(page.locator("#search")).to_have_value("canonical")
    page.goto(base + "/?country=")
    expect(page.locator("#search")).to_have_value("canonical")
    expect_stored_filters(page, {"country": []})

    # An explicit URL wins; pagination and selected jobs are never remembered.
    page.goto(base + "/?q=Python&workplace=any&sort=newest&selected=1")
    expect(page.locator("#search")).to_have_value("Python")
    expect(page.locator("#workplace-filter")).to_have_value("any")
    expect_stored_filters(page, {"q": ["Python"], "selected": [], "cursor": []})
    page.get_by_role("link", name=re.compile("Next 25 jobs")).click()
    expect(page.locator("[data-job-row]")).to_have_count(5)
    expect_stored_filters(page, {"q": ["Python"], "selected": [], "cursor": []})
    page.locator("#sort-title").click()
    expect(page.locator(".job-link").first).to_have_text("Python Engineer 1")
    page.get_by_role("button", name="Refetch jobs").click()
    expect(page.locator(".job-location").first).to_contain_text(
        "Newly fetched location", timeout=10000
    )
    expect(page.locator("#sort-filter")).to_have_value("title")
    expect(page).not_to_have_url(re.compile("cursor=|selected="))
    page.locator("#sort-title").click()
    expect(page.locator(".job-link").first).to_have_text("Python Engineer 9")
    expect(page.locator("#sort-filter")).to_have_value("-title")
    expect_stored_filters(page, {"q": ["Python"], "sort": ["-title"]})
    page.goto(base)
    expect(page.locator("[data-job-row]")).to_have_count(25)
    expect(page).not_to_have_url(re.compile("cursor=|selected="))

    # Enhanced form changes and history navigation update the remembered state.
    page.select_option("#days-filter", "90")
    expect_stored_filters(page, {"days": ["90"]})
    page.go_back()
    expect(page.locator("#days-filter")).to_have_value("0")
    expect_stored_filters(page, {"days": []})
    page.go_forward()
    expect(page.locator("#days-filter")).to_have_value("90")
    expect_stored_filters(page, {"days": ["90"]})
    page.locator("#search").fill("canonical")
    expect_stored_filters(page, {"q": ["canonical"]})
    page.get_by_role("link", name=re.compile("Search: canonical")).click()
    expect_stored_filters(page, {"q": [], "days": ["90"]})
    page.get_by_role("link", name="Career", exact=True).click()
    page.get_by_role("link", name="Jobs", exact=True).click()
    expect(page.locator("#search")).to_have_value("")
    expect(page.locator("#days-filter")).to_have_value("90")

    page.locator("#filters").get_by_role("link", name="Reset to remote jobs").click()
    expect_stored_filters(page, {"q": [], "days": [], "workplace": ["remote"]})
    page.goto(base)
    expect(page.locator("#days-filter")).to_have_value("0")
    expect(page.locator("#workplace-filter")).to_have_value("remote")

    # Corrupt or unavailable storage must preserve ordinary browsing.
    page.evaluate("localStorage.setItem('actually-remote:filters:v1', '{broken')")
    page.goto(base)
    expect(page.locator("[data-job-row]")).to_have_count(25)
    expect_stored_filters(page, {"q": [], "days": [], "workplace": ["remote"]})
    blocked_context = browser.new_context()
    blocked_context.add_init_script(
        """Object.defineProperty(window, 'localStorage', {
            get() { throw new DOMException('Unavailable', 'SecurityError'); }
        });"""
    )
    blocked = blocked_context.new_page()
    blocked_errors = []
    blocked.on("pageerror", lambda error: blocked_errors.append(str(error)))
    blocked.goto(base)
    expect(blocked.locator("[data-job-row]")).to_have_count(25)
    blocked.select_option("#days-filter", "90")
    expect(blocked.get_by_role("link", name=re.compile("Posted within: 90"))).to_have_count(1)
    assert not blocked_errors, blocked_errors
    blocked_context.close()

    nojs_context = browser.new_context(java_script_enabled=False)
    nojs = nojs_context.new_page()
    nojs.goto(base + filtered)
    nojs.get_by_role("link", name=re.compile("Search: canonical")).click()
    expect(nojs.locator("#search")).to_have_value("")
    nojs.get_by_role("link", name=re.compile("Role: engineering")).click()
    expect(nojs.get_by_role("link", name=re.compile("Role: engineering"))).to_have_count(0)
    nojs.get_by_role("link", name=re.compile("Posted within: 90")).click()
    expect(nojs.locator("#days-filter")).to_have_value("0")
    nojs.goto(base)
    expect(nojs.locator("[data-job-row]")).to_have_count(25)
    nojs.set_viewport_size({"width": 390, "height": 844})
    nojs.locator("#sort-title").click()
    expect(nojs.locator(".job-link").first).to_have_text("Python Engineer 1")
    nojs_context.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--browse-only", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="actually-remote-browser-") as temporary:
        Settings.model_config["env_file"] = None
        for field in Settings.model_fields.values():
            if isinstance(field.alias, str):
                os.environ.pop(field.alias, None)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        base = f"http://localhost:{port}"
        database = f"sqlite:///{temporary}/browser.db"
        os.environ.update(
            DATABASE_URL=database,
            BASE_URL=base,
            REMOTEFIT_ENV="dev",
            AUTO_INGEST="false",
            BROWSER_GENERATION_GATE=str(Path(temporary) / "release-generation"),
            BROWSER_MATCH_GATE=str(Path(temporary) / "release-match"),
        )
        migrate()
        engine = build_engine(database)
        with engine.begin() as conn:
            conn.execute(
                companies.insert().values(
                    id=1,
                    name="Browser Co",
                    slug="browser-co",
                    first_seen_at="2026-11-22T00:00:00+00:00",
                )
            )
            conn.execute(
                jobs.insert(),
                [
                    {
                        "id": n,
                        "company_id": 1,
                        "source": "lever",
                        "external_id": str(n),
                        "title": f"Python Engineer {n}",
                        "url": "https://example.invalid/job",
                        "apply_url": "https://example.invalid/apply",
                        "workplace_type": "remote",
                        "location_raw": "Worldwide",
                        "description_text": (
                            "Build reliable Python APIs and work with distributed teams."
                        ),
                        "description_html_safe": "<p>Build reliable Python APIs.</p>",
                        "content_hash": str(n),
                        "first_seen_at": "2026-11-22T00:00:00+00:00",
                        "last_seen_at": "2026-11-22T00:00:00+00:00",
                    }
                    for n in range(1, 31)
                ],
            )
        engine.dispose()
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "scripts.browser_smoke:create_fixture_app",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-access-log",
            ],
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(100):
                try:
                    if httpx.get(base + "/healthz", timeout=1, trust_env=False).status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.1)
            else:
                raise RuntimeError("Browser fixture server did not start")
            chrome = os.environ.get("CHROME_PATH") or shutil.which("chromium")
            mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
            if not chrome and mac.exists():
                chrome = str(mac)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=chrome, headless=True)
                context = browser.new_context(
                    viewport={"width": 1500, "height": 1000}, accept_downloads=True
                )
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on(
                    "console",
                    lambda message: (
                        errors.append(message.text) if message.type == "error" else None
                    ),
                )
                assert_browse_filters(page, base, browser)
                if args.browse_only:
                    assert not errors, errors
                    browser.close()
                    print(json.dumps({"status": "passed", "browse_filters": True}))
                    return
                page.goto(base + "/career")
                page.locator("#base-import").fill(BASE_RESUME)
                page.locator("#bank-import").fill(BANK)
                page.get_by_role("button", name="Review import", exact=True).click()
                expect(page.get_by_text("Review your import", exact=True)).to_be_visible()
                expect(page.get_by_text("Base dates retained.", exact=False)).to_be_visible()
                page.get_by_role("button", name="Accept import & save career").click()
                expect(page).to_have_url(base + "/career?saved=1")
                entry = page.locator("details.career-block").first
                entry.locator(":scope > summary").click()
                tags = entry.get_by_label("Tags, separated by commas").first
                tags.fill("backend")
                tags.evaluate("field => field.scrollIntoView({block: 'center'})")
                assert_save_keeps_position(page, "Save career")
                expect(tags).to_be_in_viewport()
                expect(tags).to_have_value("backend")
                page.goto(base + "/career?saved=1")
                assert page.evaluate("scrollY") == 0
                expect(tags).to_be_hidden()
                assert_project_form(page)
                page.goto(base + "/settings")
                page.select_option("#model", "gemini-3.5-flash-lite")
                page.locator("#api-key").fill("synthetic-browser-key")
                assert_save_keeps_position(page, "Save settings")
                expect(page.get_by_text("Settings saved.")).to_be_visible()
                expect(page.locator("#api-key")).to_have_value("")
                page.reload()
                expect(page.locator("#model")).to_have_value("gemini-3.5-flash-lite")
                page.select_option("#provider", "groq")
                expect(page.locator("#api-key")).to_be_hidden()
                expect(page.locator("#groq-model")).to_be_visible()
                page.select_option("#provider", "lm_studio")
                expect(page.locator("#groq-model")).to_be_hidden()
                page.locator("#local-model").fill("local/gemma:2")
                page.get_by_role("button", name="Save settings").click()
                expect(page.locator("#provider")).to_have_value("lm_studio")
                expect(page.locator("#local-model")).to_have_value("local/gemma:2")
                page.select_option("#provider", "gemini")
                expect(page.locator("#model")).to_have_value("gemini-3.5-flash-lite")
                page.get_by_role("button", name="Save settings").click()
                expect(page.locator("#provider")).to_have_value("gemini")
                page.goto(base + "/profile")
                page.select_option("#resident-country", "ZW")
                assert_save_keeps_position(page, "Save profile")
                page.goto(base + "/?workplace=remote")
                expect(page.locator("[data-job-row]").first).to_be_visible()
                page.get_by_role("link", name="Python Engineer 30", exact=True).click()
                match_button = page.get_by_role("button", name="Calculate match", exact=True)
                expect(match_button).to_be_visible()
                expect(page.locator(".match-loading")).to_be_hidden()
                match_button.click()
                expect(page.locator("#job-match-30 button")).to_be_disabled()
                expect(page.locator(".match-loading")).to_be_visible()
                expect(page.locator(".match-ready")).to_be_hidden()
                Path(os.environ["BROWSER_MATCH_GATE"]).touch()
                expect(page.locator("#job-match-30")).to_contain_text("84/100")
                expect(page.locator("#job-match-30")).to_contain_text("Strong match")
                expect(page.locator("[data-job-row]").first).to_be_visible()
                page.reload()
                expect(page.locator("#job-match-30")).to_contain_text("84/100")
                if args.screenshots:
                    args.screenshots.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(args.screenshots / "jobs-desktop.png"), full_page=True)
                page.goto(base + "/jobs/30")
                expect(page.locator("#job-match-30")).to_contain_text("84/100")
                page.goto(base + "/jobs/1")
                page.get_by_role("button", name="Generate application", exact=True).click()
                expect(page.locator("#resume-markdown")).to_have_value(
                    re.compile("Reduced processing time by 40%"), timeout=30000
                )
                expect(page.locator("#generation-status")).to_contain_text("Ready")
                assert_document_tab_spacing(page)
                expect(page.get_by_label("Version history")).to_be_visible()
                editor = page.locator("#resume-markdown")
                old_revision = page.locator('#document-editor input[name="revision"]').input_value()
                application_url = page.url
                view_version = page.get_by_role("button", name="View version", exact=True)
                view_version.click()
                expect(page).to_have_url(application_url + f"?revision={old_revision}")
                editor.fill(editor.input_value() + "\n\nThis sentence is my own.")
                expect(page.locator('#document-editor input[name="revision"]')).not_to_have_value(
                    old_revision, timeout=30000
                )
                expect(page.locator("#save-status")).to_contain_text("Saved")
                edited_revision = page.locator(
                    '#document-editor input[name="revision"]'
                ).input_value()
                expect(page.get_by_label("Version history")).to_have_value(edited_revision)
                expect(page.locator("#document-version option:checked")).to_contain_text("Current")
                expect(page).to_have_url(application_url)
                with page.expect_download() as download:
                    page.locator('[data-export="resume"]').click()
                pdf_path = download.value.path()
                assert "This sentence is my own" in "".join(
                    p.extract_text() for p in PdfReader(str(pdf_path)).pages
                )
                if args.screenshots:
                    page.evaluate("scrollTo(0,0)")
                    page.screenshot(path=str(args.screenshots / "editor-desktop.png"))
                current_url = page.url
                page.get_by_label("Version history").select_option(old_revision)
                # Scroll first so Chromium doesn't send the click to the PDF preview.
                view_version.scroll_into_view_if_needed()
                view_version.click()
                expect(page).to_have_url(current_url + f"?revision={old_revision}")
                expect(page.locator("#resume-markdown")).not_to_contain_text(
                    "This sentence is my own"
                )
                expect(page.locator("#resume-markdown")).to_have_attribute("readonly", "")
                expect(page.locator("#cover-markdown")).to_have_attribute("readonly", "")
                expect(page.locator('[data-export="both"]')).to_have_attribute(
                    "href", re.compile(f"revision={old_revision}")
                )
                page.get_by_role("link", name="Return to current version", exact=True).click()
                expect(page.locator("#resume-markdown")).to_contain_text("This sentence is my own")
                generation_requests = []

                def record_generation_request(request):
                    if request.method == "POST" and re.search(
                        r"/applications/\d+/generate$", request.url
                    ):
                        generation_requests.append(
                            parse_qs(request.post_data or "").get("mode", [""])[0]
                        )

                generation_probe = """() => {
                    document.addEventListener('submit', event => {
                        if (!event.target.matches('[data-run-form]')) return;
                        if (event.defaultPrevented) return;
                        const buttons = [...document.querySelectorAll('[data-run-form] button')];
                        sessionStorage.setItem('browser:generation-disabled',
                            String(buttons.length > 0 && buttons.every(button => button.disabled)));
                        queueMicrotask(() => event.submitter.click());
                    });
                }"""
                page.on("request", record_generation_request)
                page.evaluate(generation_probe)
                page.add_init_script(
                    "document.addEventListener('DOMContentLoaded', " + generation_probe + ");"
                )
                page.evaluate("sessionStorage.removeItem('browser:generation-disabled')")
                page.get_by_role("button", name="Fit to one page", exact=True).click()
                assert generation_requests == ["fit"], "The chosen action must survive disabling"
                assert page.evaluate("sessionStorage.getItem('browser:generation-disabled')") == (
                    "true"
                ), "Generation controls must disable immediately on submission"
                expect(page.get_by_role("button", name="Generate new candidate")).to_be_disabled()
                expect(page.get_by_role("button", name="Fit to one page")).to_be_disabled()
                page.evaluate(
                    """() => new Promise(resolve => {
                        document.addEventListener('htmx:afterSwap', function swapped(event) {
                            if (event.detail.target.id !== 'generation-status') return;
                            document.removeEventListener('htmx:afterSwap', swapped);
                            resolve();
                        });
                    })"""
                )
                expect(page.get_by_role("button", name="Generate new candidate")).to_be_disabled()
                expect(page.get_by_role("button", name="Fit to one page")).to_be_disabled()
                busy_context = browser.new_context(java_script_enabled=False)
                busy_page = busy_context.new_page()
                busy_page.goto(current_url)
                expect(
                    busy_page.get_by_role("button", name="Generate new candidate")
                ).to_be_disabled()
                expect(busy_page.get_by_role("button", name="Fit to one page")).to_be_disabled()
                busy_context.close()
                duplicate = context.request.post(
                    current_url + "/generate",
                    form={
                        "csrf_token": page.locator(
                            '[data-run-form] input[name="csrf_token"]'
                        ).first.input_value(),
                        "revision": edited_revision,
                        "mode": "generate",
                    },
                    headers={"Origin": base},
                )
                assert duplicate.status == 409, "The server must also reject duplicate generation"
                Path(os.environ["BROWSER_GENERATION_GATE"]).touch()
                expect(page.get_by_role("link", name="Review candidate").first).to_be_visible(
                    timeout=30000
                )
                expect(page.get_by_role("button", name="Generate new candidate")).to_be_enabled()
                expect(page.get_by_role("button", name="Fit to one page")).to_be_enabled()
                expect(page.locator("#document-version option").first).to_contain_text(
                    "Fit to one page"
                )
                expect(page.get_by_label("Version history")).to_have_value(edited_revision)
                expect(page.locator("#resume-markdown")).to_contain_text("This sentence is my own")
                page.get_by_role("link", name="Review candidate").first.click()
                expect(page.get_by_text("Review proposed changes", exact=True)).to_be_visible()
                expect(page.locator(".document-diff")).to_contain_text("This sentence is my own")
                page.get_by_role("button", name="Use this version", exact=True).click()
                expect(page.locator("#resume-markdown")).not_to_contain_text(
                    "This sentence is my own"
                )
                page.get_by_role("button", name="Cover letter", exact=True).click()
                expect(page.locator("#cover-markdown")).to_be_visible()
                expect(page.locator("#cover-markdown")).to_contain_text("Dear Browser Co team")
                with page.expect_download() as download:
                    page.locator('[data-export="both"]').click()
                import zipfile

                with zipfile.ZipFile(str(download.value.path())) as archive:
                    assert set(archive.namelist()) == {"resume.pdf", "cover_letter.pdf"}
                page.get_by_role("button", name="Mark as applied", exact=True).click()
                expect(page.locator(".application-progress")).to_contain_text("Applied")
                page.goto(base + "/applications")
                expect(page.locator(".application-list")).to_contain_text("Applied")
                page.set_viewport_size({"width": 390, "height": 844})
                page.goto(base + "/jobs/1")
                expect(
                    page.get_by_role("button", name="Generate application", exact=True)
                ).to_be_visible()
                apply = page.locator(".apply-link")
                assert apply.evaluate(
                    "e => getComputedStyle(e).color !== getComputedStyle(e).backgroundColor"
                )
                assert page.locator('.state-buttons button[aria-pressed="false"]').first.evaluate(
                    "e => getComputedStyle(e).backgroundColor === 'rgba(0, 0, 0, 0)'"
                )
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if args.screenshots:
                    page.screenshot(path=str(args.screenshots / "job-mobile.png"), full_page=True)
                page.goto(current_url)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert_document_tab_spacing(page)
                if args.screenshots:
                    page.screenshot(
                        path=str(args.screenshots / "editor-mobile.png"), full_page=True
                    )
                nojs_context = browser.new_context(java_script_enabled=False)
                nojs = nojs_context.new_page()
                nojs.goto(base + "/jobs/2")
                nojs.get_by_role("button", name="Calculate match", exact=True).click()
                expect(nojs.locator("#job-match-2")).to_contain_text("84/100")
                nojs.goto(current_url)
                nojs.locator("#cover-markdown").fill(
                    "# Browser Person\n\nA letter edited without JavaScript."
                )
                nojs.get_by_role("button", name="Save documents", exact=True).click()
                expect(nojs.locator("#cover-markdown")).to_contain_text("edited without JavaScript")
                nojs.get_by_label("Version history").select_option(old_revision)
                nojs.get_by_role("button", name="View version", exact=True).click()
                expect(nojs).to_have_url(current_url + f"?revision={old_revision}")
                expect(nojs.locator("#cover-markdown")).not_to_contain_text(
                    "edited without JavaScript"
                )
                expect(nojs.locator("#cover-markdown")).to_have_attribute("readonly", "")
                nojs.goto(base + "/jobs/1")
                nojs.locator("#job-note").fill("Private local note.")
                nojs.get_by_role("button", name="Save note", exact=True).click()
                expect(nojs.locator("#job-note")).to_have_value("Private local note.")
                page.goto(base + "/jobs/2")
                page.get_by_role("button", name="Generate application", exact=True).click()
                expect(page.locator("#generation-status")).to_contain_text("HTTP 503")
                expect(page.locator("#generation-status")).to_contain_text("high demand")
                assert "PRIVATE_CAREER_TEXT" not in page.locator("#generation-status").inner_text()
                expect(page.get_by_role("button", name="Generate new candidate")).to_be_enabled()
                page.evaluate("sessionStorage.removeItem('browser:generation-disabled')")
                page.get_by_role("button", name="Retry generation", exact=True).click()
                assert generation_requests == ["fit", "generate"]
                assert (
                    page.evaluate("sessionStorage.getItem('browser:generation-disabled')") == "true"
                )
                expect(page.locator("#generation-status")).not_to_contain_text("HTTP 503")
                expect(page.get_by_role("link", name="Review candidate").first).to_be_visible(
                    timeout=30000
                )
                page.get_by_role("link", name="Review candidate").first.click()
                page.get_by_role("button", name="Use this version", exact=True).click()
                expect(page.locator("#resume-markdown")).to_have_value(
                    re.compile("Reduced processing time by 40%")
                )
                expect(page.locator("#generation-status .error")).to_have_count(0)
                if args.screenshots:
                    page.set_viewport_size({"width": 1500, "height": 1000})
                    page.screenshot(path=str(args.screenshots / "editor-after-retry.png"))
                assert not errors, errors
                browser.close()
            print(
                json.dumps(
                    {
                        "status": "passed",
                        "browse_filters_and_local_storage": True,
                        "local_import_review": True,
                        "encrypted_settings_form": True,
                        "job_generation": True,
                        "manual_match_rating_and_cache": True,
                        "native_no_js_match_rating": True,
                        "autosave_and_pdf_content": True,
                        "visible_version_history_and_native_navigation": True,
                        "fitting_review": True,
                        "zip_download": True,
                        "explicit_application_progress": True,
                        "mobile_without_overflow": True,
                        "native_no_js_editing": True,
                        "manual_retry_after_overload": True,
                        "stale_errors_cleared": True,
                        "document_tab_spacing": True,
                        "generation_controls_lock_until_finished": True,
                        "console_errors": errors,
                    }
                )
            )
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
