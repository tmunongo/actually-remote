"""Offline local-workspace browser acceptance; synthetic data and a fake writer."""

import argparse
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

import httpx
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader

from remotefit.documents.gemini import FitProposal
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

    async def complete(self, api_key, model, instruction, payload, schema):
        if (
            payload.get("job", {}).get("title") == "Python Engineer 2"
            and not self.overload_reported
        ):
            self.overload_reported = True
            raise SyntheticOverload("synthetic-browser-key PRIVATE_CAREER_TEXT")
        if schema is FitProposal:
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
    return app


def assert_document_tab_spacing(page):
    assert page.get_by_role("group", name="Document", exact=True).evaluate(
        """group => {
            const [resume, cover] = group.querySelectorAll('button');
            return cover.getBoundingClientRect().left - resume.getBoundingClientRect().right >= 8;
        }"""
    ), "Résumé and Cover letter buttons must have a visible gap"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path)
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
            DATABASE_URL=database, BASE_URL=base, REMOTEFIT_ENV="dev", AUTO_INGEST="false"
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
                page.goto(base + "/career")
                page.locator("#base-import").fill(BASE_RESUME)
                page.locator("#bank-import").fill(BANK)
                page.get_by_role("button", name="Review import", exact=True).click()
                expect(page.get_by_text("Review your import", exact=True)).to_be_visible()
                expect(page.get_by_text("Base dates retained.", exact=False)).to_be_visible()
                page.get_by_role("button", name="Accept import & save career").click()
                expect(page).to_have_url(base + "/career?saved=1")
                page.goto(base + "/settings")
                page.select_option("#model", "gemini-3.5-flash-lite")
                page.locator("#api-key").fill("synthetic-browser-key")
                page.get_by_role("button", name="Save settings").click()
                expect(page.get_by_text("Settings saved.")).to_be_visible()
                expect(page.locator("#api-key")).to_have_value("")
                page.reload()
                expect(page.locator("#model")).to_have_value("gemini-3.5-flash-lite")
                page.goto(base + "/profile")
                page.select_option("#resident-country", "ZW")
                page.get_by_role("button", name="Save profile", exact=True).click()
                page.goto(base + "/?workplace=remote&selected=1")
                expect(page.locator("[data-job-row]").first).to_be_visible()
                if args.screenshots:
                    args.screenshots.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(args.screenshots / "jobs-desktop.png"), full_page=True)
                page.goto(base + "/jobs/1")
                page.get_by_role("button", name="Generate application", exact=True).click()
                expect(page.locator("#resume-markdown")).to_have_value(
                    re.compile("Reduced processing time by 40%"), timeout=30000
                )
                expect(page.locator("#generation-status")).to_contain_text("Ready")
                assert_document_tab_spacing(page)
                editor = page.locator("#resume-markdown")
                old_revision = page.locator('#document-editor input[name="revision"]').input_value()
                editor.fill(editor.input_value() + "\n\nThis sentence is my own.")
                expect(page.locator('#document-editor input[name="revision"]')).not_to_have_value(
                    old_revision, timeout=30000
                )
                expect(page.locator("#save-status")).to_contain_text("Saved")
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
                page.get_by_role("button", name="Fit to one page", exact=True).click()
                expect(page.get_by_role("link", name="Review candidate").first).to_be_visible(
                    timeout=30000
                )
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
                nojs.goto(current_url)
                nojs.locator("#cover-markdown").fill(
                    "# Browser Person\n\nA letter edited without JavaScript."
                )
                nojs.get_by_role("button", name="Save documents", exact=True).click()
                expect(nojs.locator("#cover-markdown")).to_contain_text("edited without JavaScript")
                nojs.goto(base + "/jobs/1")
                nojs.locator("#job-note").fill("Private local note.")
                nojs.get_by_role("button", name="Save note", exact=True).click()
                expect(nojs.locator("#job-note")).to_have_value("Private local note.")
                page.goto(base + "/jobs/2")
                page.get_by_role("button", name="Generate application", exact=True).click()
                expect(page.locator("#generation-status")).to_contain_text("HTTP 503")
                expect(page.locator("#generation-status")).to_contain_text("high demand")
                assert "PRIVATE_CAREER_TEXT" not in page.locator("#generation-status").inner_text()
                page.get_by_role("button", name="Retry generation", exact=True).click()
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
                        "local_import_review": True,
                        "encrypted_settings_form": True,
                        "job_generation": True,
                        "autosave_and_pdf_content": True,
                        "fitting_review": True,
                        "zip_download": True,
                        "explicit_application_progress": True,
                        "mobile_without_overflow": True,
                        "native_no_js_editing": True,
                        "manual_retry_after_overload": True,
                        "stale_errors_cleared": True,
                        "document_tab_spacing": True,
                        "console_errors": errors,
                    }
                )
            )
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
