"""Offline browser regressions with an isolated DB, synthetic user and local server.

Set CHROME_PATH or install Playwright Chromium. No real .env, SMTP, production
accounts or external websites are used. Run with: uv run python scripts/browser_smoke.py
"""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

from remotefit.auth.repository import AuthStore
from remotefit.domain.eligibility import Assessment, EligibilityScope, Signal
from remotefit.settings import Settings
from remotefit.store.assessments import save
from remotefit.store.database import build_engine
from remotefit.store.migrate import migrate
from remotefit.store.models import companies, jobs


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="remotefit-browser-") as directory:
        Settings.model_config["env_file"] = None
        for field in Settings.model_fields.values():
            if isinstance(field.alias, str):
                os.environ.pop(field.alias, None)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        base = f"http://localhost:{port}"
        url = f"sqlite:///{directory}/browser.db"
        os.environ.update(
            DATABASE_URL=url,
            REMOTEFIT_ENV="dev",
            MAILER_BACKEND="console",
            BASE_URL=base,
            SECRET_KEY="isolated-browser-check-only-secret",
        )
        os.environ.pop("REMOTEFIT_DEV_AUTOLOGIN", None)
        migrate()
        engine = build_engine(url)
        now = datetime.now(UTC).isoformat()
        with engine.begin() as conn:
            conn.execute(
                companies.insert().values(
                    id=1, name="Browser fixture", slug="browser-fixture", first_seen_at=now
                )
            )
            conn.execute(
                jobs.insert(),
                [
                    {
                        "id": n,
                        "company_id": 1,
                        "source": "ashby" if n % 2 else "greenhouse",
                        "external_id": str(n),
                        "title": f"Python Engineer {n}",
                        "workplace_type": "remote",
                        "role_family": "engineering",
                        "seniority": "unknown",
                        "url": "https://example.invalid/job",
                        "description_text": "Build reliable systems.",
                        "description_html_safe": "<p>Build reliable systems.</p>",
                        "content_hash": str(n),
                        "first_seen_at": now,
                        "last_seen_at": now,
                    }
                    for n in range(1, 31)
                ],
            )
        for job_id, scope, quote in [
            (1, EligibilityScope(kind="countries", countries=frozenset({"US"})), "US only"),
            (2, EligibilityScope(kind="worldwide"), "Work from anywhere in the world"),
        ]:
            save(
                engine,
                job_id,
                Assessment(
                    explicit=True,
                    scope=scope,
                    signals=[
                        Signal(
                            kind="geography",
                            polarity=1,
                            weight=3,
                            snippet=quote,
                            source_url="https://example.invalid/job",
                            extractor="browser.fixture",
                        )
                    ],
                ),
            )
        token = AuthStore(engine).issue("browser@example.org")
        engine.dispose()
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "remotefit.web.app:create_app",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-access-log",
            ],
            cwd=directory,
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
                raise RuntimeError("Local test server did not start")
            chrome = os.environ.get("CHROME_PATH") or shutil.which("chromium")
            mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
            if not chrome and mac.exists():
                chrome = str(mac)
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=chrome, headless=True)
                context = browser.new_context(viewport={"width": 1500, "height": 950})
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on(
                    "console",
                    lambda message: (
                        errors.append(message.text) if message.type == "error" else None
                    ),
                )
                page.goto(base + "/jobs/1?country=ZW", wait_until="networkidle")
                expect(page.locator("#evidence")).to_contain_text("Restricted 3%")
                page.goto(base + "/jobs/1?country=US", wait_until="networkidle")
                expect(page.locator("#evidence")).to_contain_text("Confirmed 97%")
                page.goto(
                    base + "/?country=ZW&sort=eligibility&selected=2", wait_until="networkidle"
                )
                expect(page.locator("[data-job-row]").first).to_have_attribute("data-job-row", "2")
                expect(page.locator("#evidence")).to_contain_text("Work from anywhere in the world")
                expect(page.locator('link[href="/components/EligibilityMark.css"]')).to_have_count(
                    1
                )
                page.screenshot(path="/private/tmp/actually-remote-p4-desktop.png", full_page=True)
                page.goto(base + "/?workplace=remote&sort=newest", wait_until="networkidle")
                expect(page.locator("[data-job-row]")).to_have_count(25)
                page.get_by_role("link", name="Next 25 jobs →", exact=True).click()
                expect(page.locator("[data-job-row]")).to_have_count(5)
                page.reload(wait_until="networkidle")
                expect(page.locator("[data-job-row]")).to_have_count(5)
                page.get_by_role("link", name="First page", exact=True).click()
                expect(page.locator("[data-job-row]")).to_have_count(25)
                page.locator(".job-link").first.click()
                expect(page.locator("#detail-panel h2")).to_contain_text("Python Engineer")
                page.go_back(wait_until="networkidle")
                expect(page.locator("#detail-panel h2")).to_have_text("Choose a role")
                page.locator("#source-filter").select_option("ashby")
                expect(page).to_have_url(re.compile("source=ashby"))
                page.locator("#search").fill("Python")
                expect(page).to_have_url(re.compile("q=Python"))
                assert "source=ashby" in page.url
                page.goto(base + "/signin/confirm?token=" + token)
                page.get_by_role("button", name="Sign in to Actually Remote", exact=True).click()
                page.wait_for_url("**/profile")
                page.goto(base + "/?workplace=remote&sort=newest")
                page.locator("h1").click()
                page.keyboard.press("j")
                selected = page.locator(".is-keyboard-selected").get_attribute("data-job-row")
                for key, label in (("a", "Applied"), ("s", "Saved")):
                    page.keyboard.press(key)
                    expect(
                        page.locator(f'[data-job-row="{selected}"] .personal-mark')
                    ).to_contain_text(label)
                expect(page.locator(".htmx-settling")).to_have_count(0)
                page.keyboard.press("?")
                expect(page.locator("#shortcut-help")).to_be_visible()
                page.get_by_role("button", name="Close shortcuts").click()
                page.set_viewport_size({"width": 390, "height": 844})
                assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
                page.locator(".job-link").first.click()
                expect(page).to_have_url(re.compile("/jobs/"))
                plain = browser.new_context(
                    storage_state=context.storage_state(), java_script_enabled=False
                )
                nojs = plain.new_page()
                nojs.goto(base + f"/jobs/{selected}")
                nojs.locator("#job-note").fill("No-JavaScript browser check")
                nojs.get_by_role("button", name="Save note", exact=True).click()
                expect(nojs.locator("#job-note")).to_have_value("No-JavaScript browser check")
                nojs.goto(base + "/?source=ashby&workplace=remote&sort=newest")
                nojs.locator(".saved-section > summary").click()
                nojs.locator("#search-name").fill("Browser fixture search")
                nojs.get_by_role("button", name="Save search", exact=True).click()
                expect(nojs).to_have_url(base + "/searches")
                nojs.get_by_role("link", name="Browser fixture search", exact=True).click()
                assert "source=ashby" in nojs.url
                assert not errors, errors
                browser.close()
            print(
                json.dumps(
                    {
                        "status": "passed",
                        "sign_in": True,
                        "personal_eligibility_and_evidence": True,
                        "history": True,
                        "search_filters": True,
                        "keyboard_state": True,
                        "mobile_detail": True,
                        "no_js_notes_and_searches": True,
                    }
                )
            )
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
