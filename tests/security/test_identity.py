import hashlib
import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from selectolax.lexbor import LexborHTMLParser
from sqlalchemy import func, insert, select, update

from remotefit.auth.repository import digest
from remotefit.auth.security import COOKIE, HEADERS
from remotefit.settings import Settings
from remotefit.store.migrate import migrate
from remotefit.store.models import (
    applications,
    audit_log,
    companies,
    jobs,
    login_tokens,
    oauth_identities,
    profiles,
    saved_searches,
    sessions,
    user_job_state,
    users,
)
from remotefit.web.app import create_app

BASE = "https://testserver"
ORIGIN = {"Origin": BASE}


class Inbox:
    def __init__(self):
        self.messages = []

    def send_login_link(self, email, link):
        self.messages.append((email, link))


def hidden(response, name):
    node = LexborHTMLParser(response.text).css_first(f'input[name="{name}"]')
    assert node is not None, response.text[:500]
    return node.attributes["value"]


def csrf(client, path="/profile"):
    return hidden(client.get(path), "csrf_token")


def login(client, inbox, email="alice@example.org"):
    token = csrf(client, "/signin")
    response = client.post("/signin", data={"email": email, "csrf_token": token}, headers=ORIGIN)
    assert response.status_code == 200
    address, link = inbox.messages[-1]
    assert address == email
    preview = client.get(link)
    response = client.post(
        "/signin/confirm",
        data={"token": hidden(preview, "token"), "csrf_token": hidden(preview, "csrf_token")},
        headers=ORIGIN,
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    return client.cookies[COOKIE]


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/accounts.db")
    monkeypatch.setenv("BASE_URL", BASE)
    migrate()
    inbox = Inbox()
    app = create_app(Settings(), inbox)
    with TestClient(app, base_url=BASE) as client:
        yield app, client, inbox
    app.state.engine.dispose()


def sample_profile(**changes):
    return {
        "resident_country": "ZW",
        "timezone": "Africa/Harare",
        "max_tz_difference_hours": "4",
        "work_authorizations": ["GB", "DE"],
        "accepted_hiring_modes": ["employee", "contractor", "eor"],
        "keywords": "Python, systems",
        "default_min_label": "likely",
        "digest_frequency": "off",
        **changes,
    }


def test_get_preview_does_not_consume_link_and_single_use(site):
    app, client, inbox = site
    request_token = csrf(client, "/signin")
    client.post(
        "/signin", data={"email": "alice@example.org", "csrf_token": request_token}, headers=ORIGIN
    )
    link = inbox.messages[-1][1]
    for _ in range(2):
        assert client.get(link).status_code == 200
    with app.state.engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(users)).scalar_one() == 0
        row = conn.execute(select(login_tokens)).one()
        assert row.used_at is None
        raw = parse_qs(urlsplit(link).query)["token"][0]
        assert row.token_hash == hashlib.sha256(raw.encode()).hexdigest()
        assert raw != row.token_hash
    preview = client.get(link)
    payload = {"token": hidden(preview, "token"), "csrf_token": hidden(preview, "csrf_token")}
    assert (
        client.post(
            "/signin/confirm", data=payload, headers=ORIGIN, follow_redirects=False
        ).status_code
        == 303
    )
    payload["csrf_token"] = csrf(client)
    assert client.post("/signin/confirm", data=payload, headers=ORIGIN).status_code == 400


def test_expired_token_cannot_sign_in(site):
    app, client, inbox = site
    client.post(
        "/signin",
        data={"email": "alice@example.org", "csrf_token": csrf(client, "/signin")},
        headers=ORIGIN,
    )
    with app.state.engine.begin() as conn:
        conn.execute(update(login_tokens).values(expires_at="2000-01-01T00:00:00+00:00"))
    preview = client.get(inbox.messages[-1][1])
    assert (
        client.post(
            "/signin/confirm",
            data={"token": hidden(preview, "token"), "csrf_token": hidden(preview, "csrf_token")},
            headers=ORIGIN,
        ).status_code
        == 400
    )
    assert COOKIE not in client.cookies


def test_login_rotation_session_hash_and_cookie_flags(site):
    app, client, inbox = site
    old = login(client, inbox)
    new = login(client, inbox)
    assert old != new and len(new) == 43
    assert app.state.auth_store.resolve(old) is None
    response = client.get("/profile")
    cookie = response.headers["set-cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert "Path=/" in cookie and "Domain=" not in cookie
    with app.state.engine.connect() as conn:
        row = conn.execute(select(sessions)).one()
        assert row.id_hash == digest(new) and row.id_hash != new
        assert row.csrf_token != new
        user = conn.execute(select(users)).one()
        assert user.email_verified_at and not user.is_admin


@pytest.mark.parametrize(
    "path",
    [
        "/signin",
        "/signin/confirm",
        "/country",
        "/profile",
        "/profile/preview",
        "/logout",
        "/sessions/revoke",
        "/profile/delete",
    ],
)
def test_every_state_route_rejects_missing_or_invalid_csrf(site, path):
    _, client, inbox = site
    login(client, inbox)
    assert client.post(path, data={}, headers=ORIGIN).status_code == 403
    assert client.post(path, data={"csrf_token": "wrong"}, headers=ORIGIN).status_code == 403
    assert client.post(path, data={"csrf_token": "非ASCII"}, headers=ORIGIN).status_code == 403
    token = csrf(client)
    assert client.post(path, data={"csrf_token": token}).status_code == 403
    assert (
        client.post(
            path, data={"csrf_token": token}, headers={"Origin": "https://evil.invalid"}
        ).status_code
        == 403
    )


def test_profile_persists_and_builds_audience_and_live_fragment(site):
    app, client, inbox = site
    login(client, inbox)
    payload = sample_profile(csrf_token=csrf(client))
    response = client.post(
        "/profile/preview", data=payload, headers={**ORIGIN, "HX-Request": "true"}
    )
    assert response.status_code == 200 and '<section id="profile-summary"' in response.text
    assert "<html" not in response.text and "Zimbabwe" in response.text and "UTC+2" in response.text
    response = client.post("/profile", data=payload, headers=ORIGIN)
    assert response.status_code == 200 and "Your profile has been saved" in response.text
    user = app.state.auth_store.resolve(client.cookies[COOKIE]).user
    from remotefit.services.profiles import audience

    saved = app.state.profiles.get(user.id)
    viewer = audience(saved)
    assert viewer is not None and viewer.resident_country == "ZW" and viewer.utc_offset == 2
    assert viewer.authorized_countries == {"DE", "GB"}
    assert viewer.max_tz_difference_hours == 4
    assert saved["share_outcomes"] == 0 and saved["digest_frequency"] == "off"


def test_profile_validation_and_autoescape(site):
    _, client, inbox = site
    login(client, inbox)
    data = sample_profile(csrf_token=csrf(client), keywords='<script>alert("x")</script>')
    assert client.post("/profile", data=data, headers=ORIGIN).status_code == 200
    page = client.get("/profile")
    assert '<script>alert("x")</script>' not in page.text and "&lt;script&gt;" in page.text
    data.update(resident_country="XX", timezone="Invalid/Zone", max_tz_difference_hours="-1")
    assert client.post("/profile", data=data, headers=ORIGIN).status_code == 422


@pytest.mark.parametrize("path", ["/profile", "/profile/export", "/admin"])
def test_signed_out_personal_routes_require_authentication(site, path):
    _, client, _ = site
    assert client.get(path).status_code == 401


def test_idor_profile_preview_export_ignore_foreign_user_ids(site):
    app, alice, inbox = site
    login(alice, inbox)
    with TestClient(app, base_url=BASE) as bob:
        login(bob, inbox, "bob@example.org")
        a = app.state.auth_store.resolve(alice.cookies[COOKIE]).user.id
        b = app.state.auth_store.resolve(bob.cookies[COOKIE]).user.id
        data = sample_profile(csrf_token=csrf(alice), user_id=str(b), is_admin="1")
        assert alice.post(f"/profile?user_id={b}", data=data, headers=ORIGIN).status_code == 200
        assert app.state.profiles.get(b)["resident_country"] is None
        assert app.state.profiles.get(a)["resident_country"] == "ZW"
        page = alice.get(f"/profile?user_id={b}")
        assert "alice@example.org" in page.text and "bob@example.org" not in page.text
        preview = alice.post(f"/profile/preview?user_id={b}", data=data, headers=ORIGIN)
        assert "Zimbabwe" in preview.text
        exported = alice.get(f"/profile/export?user_id={b}")
        assert exported.json()["user"]["id"] == a
        assert "bob@example.org" not in exported.text
        assert "attachment" in exported.headers["content-disposition"]
        assert alice.get("/admin").status_code == 403


@pytest.mark.parametrize("action", ["/logout", "/sessions/revoke", "/profile/delete"])
def test_idor_revocation_and_deletion_never_touch_other_account(site, action):
    app, alice, inbox = site
    login(alice, inbox)
    with TestClient(app, base_url=BASE) as bob:
        b_cookie = login(bob, inbox, "bob@example.org")
        b = app.state.auth_store.resolve(b_cookie).user.id
        response = alice.post(
            f"{action}?user_id={b}",
            data={"user_id": b, "csrf_token": csrf(alice), "confirmation": "DELETE"},
            headers=ORIGIN,
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert app.state.auth_store.resolve(b_cookie) is not None
        assert bob.get("/profile").status_code == 200
        assert COOKIE not in alice.cookies


def test_expiry_disabled_account_and_sliding_session(site):
    app, client, inbox = site
    raw = login(client, inbox)
    old_expiry = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    with app.state.engine.begin() as conn:
        conn.execute(
            update(sessions).values(last_seen_at="2000-01-01T00:00:00+00:00", expires_at=old_expiry)
        )
    assert client.get("/profile").status_code == 200
    with app.state.engine.connect() as conn:
        assert conn.execute(select(sessions.c.expires_at)).scalar_one() > old_expiry
    with app.state.engine.begin() as conn:
        conn.execute(update(users).values(status="disabled"))
    assert app.state.auth_store.resolve(raw) is None
    assert client.get("/profile").status_code == 401
    with app.state.engine.begin() as conn:
        conn.execute(update(users).values(status="active"))
        conn.execute(update(sessions).values(expires_at="2000-01-01T00:00:00+00:00"))
    assert client.get("/profile").status_code == 401


def test_delete_cascades_every_personal_table_and_pending_tokens(site):
    app, client, inbox = site
    login(client, inbox)
    user_id = app.state.auth_store.resolve(client.cookies[COOKIE]).user.id
    with app.state.engine.begin() as conn:
        conn.execute(
            insert(companies).values(id=1, name="Example", slug="example", first_seen_at="now")
        )
        conn.execute(
            insert(jobs).values(
                id=1,
                company_id=1,
                source="test",
                external_id="1",
                url="https://example.org",
                title="Engineer",
                content_hash="hash",
                first_seen_at="now",
                last_seen_at="now",
            )
        )
        conn.execute(
            insert(user_job_state).values(
                user_id=user_id, job_id=1, status="saved", updated_at="now"
            )
        )
        conn.execute(insert(applications).values(user_id=user_id, job_id=1, notes="private"))
        conn.execute(
            insert(saved_searches).values(
                user_id=user_id, name="mine", query_string="q=python", created_at="now"
            )
        )
        conn.execute(
            insert(oauth_identities).values(provider="test", subject="subject", user_id=user_id)
        )
    app.state.auth_store.issue("alice@example.org")
    assert (
        client.post(
            "/profile/delete",
            data={"csrf_token": csrf(client), "confirmation": "DELETE"},
            headers=ORIGIN,
            follow_redirects=False,
        ).status_code
        == 303
    )
    with app.state.engine.connect() as conn:
        for table in (
            users,
            profiles,
            sessions,
            login_tokens,
            user_job_state,
            applications,
            saved_searches,
            oauth_identities,
        ):
            assert conn.execute(select(func.count()).select_from(table)).scalar_one() == 0
        assert (
            conn.execute(
                select(func.count()).select_from(audit_log).where(audit_log.c.user_id == user_id)
            ).scalar_one()
            == 0
        )
        assert "alice@example.org" not in json.dumps(
            [tuple(r) for r in conn.execute(select(audit_log))]
        )


def test_enumeration_safe_rate_limited_and_failed_mail(site):
    app, client, inbox = site
    token = csrf(client, "/signin")
    responses = []
    for email in ["alice@example.org"] * 5 + ["new@example.org", "not-an-email"]:
        response = client.post(
            "/signin", data={"email": email, "csrf_token": token}, headers=ORIGIN
        )
        assert response.status_code == 200
        notice = LexborHTMLParser(response.text).css_first(".notice")
        assert notice is not None
        responses.append(notice.text())
    assert len(set(responses)) == 1
    assert len([m for m in inbox.messages if m[0] == "alice@example.org"]) == 3

    def failed(email, link):
        raise RuntimeError("do not expose mail recipient or credentials")

    app.state.login.mailer.send_login_link = failed
    response = client.post(
        "/signin", data={"email": "fail@example.org", "csrf_token": token}, headers=ORIGIN
    )
    assert "do not expose" not in response.text and response.status_code == 200


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/signin",
        "/signin/confirm?token=test",
        "/healthz",
        "/not-found",
        "/profile",
        "/admin",
        "/static/css/app.css",
        "/components/ProfileSummary.css",
    ],
)
def test_headers_on_every_route_class(site, path):
    _, client, _ = site
    response = client.get(path)
    for name, value in HEADERS.items():
        if name == "Referrer-Policy" and path.startswith("/signin"):
            assert response.headers[name] == "strict-origin"
        else:
            assert response.headers[name] == value


def test_no_inline_scripts_styles_or_template_source_exposure(site):
    _, client, inbox = site
    login(client, inbox)
    for path in (
        "/",
        "/signin",
        "/profile",
        "/signin/confirm?token=%22%3E%3Cscript%3Eevil%3C/script%3E",
    ):
        response = client.get(path)
        tree = LexborHTMLParser(response.text)
        assert not tree.css("style, [style], [onclick], [onload]")
        assert all(script.attributes.get("src") for script in tree.css("script"))
        for node in tree.css("script[src], link[rel=stylesheet]"):
            target = node.attributes.get("src") or node.attributes["href"]
            assert target and target.startswith("/")
    assert client.get("/components/Profile.jinja").status_code == 404
    assert "/components/ProfileSummary.css" in client.get("/profile").text


def test_country_cookie_override_and_invalid_country(site):
    _, client, _ = site
    assert "UTC+2" in client.get("/?country=ZW").text
    assert not client.cookies
    response = client.post(
        "/country", data={"country": "ZW", "csrf_token": csrf(client, "/signin")}, headers=ORIGIN
    )
    assert response.status_code == 200 and client.cookies["country"] == "ZW"
    assert "UTC+2" in client.get("/").text
    assert "Germany" in client.get("/?country=DE").text
    assert client.get("/?country=XX").status_code == 400
    assert set(client.cookies.keys()) == {"country"}


def test_request_body_limit(site):
    _, client, _ = site
    response = client.post("/signin", content=b"a" * 65537, headers=ORIGIN)
    assert response.status_code == 413
    assert response.headers["Content-Security-Policy"]


def test_expired_anonymous_csrf_and_referer_fallback(site, monkeypatch):
    import time

    from itsdangerous.timed import TimestampSigner

    _, client, _ = site
    with monkeypatch.context() as temporary:
        temporary.setattr(TimestampSigner, "get_timestamp", lambda self: int(time.time()) - 4000)
        expired = csrf(client, "/signin")
    assert (
        client.post(
            "/country", data={"country": "ZW", "csrf_token": expired}, headers=ORIGIN
        ).status_code
        == 403
    )
    token = csrf(client, "/signin")
    assert (
        client.post(
            "/country",
            data={"country": "ZW", "csrf_token": token},
            headers={"Referer": BASE + "/"},
            follow_redirects=False,
        ).status_code
        == 303
    )


def test_confirmation_rate_limit(site):
    _, client, _ = site
    token = csrf(client, "/signin")
    for _ in range(30):
        assert (
            client.post(
                "/signin/confirm", data={"token": "not-valid", "csrf_token": token}, headers=ORIGIN
            ).status_code
            == 400
        )
    assert (
        client.post(
            "/signin/confirm", data={"token": "not-valid", "csrf_token": token}, headers=ORIGIN
        ).status_code
        == 429
    )


def test_sign_out_everywhere_covers_other_sessions(site):
    app, first, inbox = site
    login(first, inbox)
    with TestClient(app, base_url=BASE) as second:
        second_raw = login(second, inbox)
        assert (
            first.post(
                "/sessions/revoke",
                data={"csrf_token": csrf(first)},
                headers=ORIGIN,
                follow_redirects=False,
            ).status_code
            == 303
        )
        assert app.state.auth_store.resolve(second_raw) is None
        assert second.get("/profile").status_code == 401


def test_create_admin_and_purge_commands(site):
    from typer.testing import CliRunner

    from remotefit.cli import app as cli

    app, client, inbox = site
    runner = CliRunner()
    assert runner.invoke(cli, ["create-admin", "admin@example.org"]).exit_code == 0
    login(client, inbox, "admin@example.org")
    assert client.get("/admin").status_code == 200
    with app.state.engine.begin() as conn:
        conn.execute(update(sessions).values(expires_at="2000-01-01T00:00:00+00:00"))
    assert runner.invoke(cli, ["purge-expired"]).exit_code == 0
    with app.state.engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(sessions)).scalar_one() == 0
        assert conn.execute(select(func.count()).select_from(login_tokens)).scalar_one() == 0


def test_errors_keep_security_headers_and_do_not_log_sensitive_exception(site, caplog):
    app, client, _ = site

    @app.get("/test-error")
    def error():
        raise RuntimeError("alice@example.org secret-token 203.0.113.2")

    response = client.get("/test-error")
    assert response.status_code == 500
    assert response.headers["Content-Security-Policy"]
    assert "alice@example.org" not in caplog.text and "secret-token" not in caplog.text
    assert "203.0.113.2" not in caplog.text


def test_query_tokens_are_not_in_uvicorn_access_log(site, caplog):
    import logging

    logger = logging.getLogger("uvicorn.access")
    logger.info("GET /signin/confirm?token=do-not-log")
    assert "do-not-log" not in caplog.text


def test_development_autologin_is_explicit(site):
    app, _, _ = site
    settings = Settings(REMOTEFIT_DEV_AUTOLOGIN="dev@example.org")
    dev_app = create_app(settings, Inbox())
    with TestClient(dev_app, base_url=BASE) as client:
        assert client.get("/profile").status_code == 200
        assert "dev@example.org" in client.get("/profile").text
