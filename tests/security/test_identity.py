"""Local-workspace regressions replacing the retired hosted login contracts."""

import pytest
from fastapi.testclient import TestClient
from selectolax.lexbor import LexborHTMLParser
from sqlalchemy import func, select

from remotefit.settings import Settings
from remotefit.store.migrate import migrate
from remotefit.store.models import users
from remotefit.web.app import create_app

BASE = "http://localhost:8000"


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/local.db")
    migrate()
    app = create_app(Settings())
    with TestClient(app, base_url=BASE) as client:
        yield app, client


def csrf(client):
    node = LexborHTMLParser(client.get("/profile").text).css_first('input[name="csrf_token"]')
    assert node is not None
    return node.attributes["value"]


def test_workspace_without_login_is_stable_and_does_not_issue_auth_cookies(site):
    app, client = site
    assert client.get("/profile").status_code == 200
    assert client.get("/searches").status_code == 200
    assert not client.cookies
    assert "Sign in" not in client.get("/").text
    with app.state.engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(users)).scalar_one() == 1
    for path in ("/signin", "/signin/confirm", "/admin", "/admin/health"):
        assert client.get(path).status_code == 404


@pytest.mark.parametrize("origin", [None, "null", "https://evil.invalid"])
def test_cross_origin_mutations_rejected(site, origin):
    _, client = site
    headers = {"Origin": origin} if origin else {}
    assert (
        client.post(
            "/country", data={"country": "ZW", "csrf_token": csrf(client)}, headers=headers
        ).status_code
        == 403
    )


def test_csrf_and_saved_preferences_survive_new_browser(site):
    app, client = site
    assert (
        client.post("/country", data={"country": "ZW"}, headers={"Origin": BASE}).status_code == 403
    )
    response = client.post(
        "/country", data={"country": "ZW", "csrf_token": csrf(client)}, headers={"Origin": BASE}
    )
    assert response.status_code == 200
    assert "Zimbabwe" in client.get("/").text
    with TestClient(app, base_url=BASE) as other:
        assert "Zimbabwe" in other.get("/").text
    assert "local@" not in client.get("/profile").text


def test_headers_host_and_body_limits(site):
    _, client = site
    assert client.get("/", headers={"Host": "evil.invalid"}).status_code == 400
    for path in ("/", "/profile", "/missing", "/static/css/app.css"):
        response = client.get(path)
        assert response.headers["Cache-Control"] == "private, no-store"
        assert response.headers["X-Robots-Tag"] == "noindex"
        assert response.headers["Content-Security-Policy"]
    assert (
        client.post("/country", content=b"a" * 65537, headers={"Origin": BASE}).status_code == 413
    )


def test_errors_do_not_disclose_private_content(site, caplog):
    app, client = site

    @app.get("/test-error")
    def fail():
        raise RuntimeError("private@example.org secret-token")

    assert client.get("/test-error").status_code == 500
    assert "private@example.org" not in caplog.text and "secret-token" not in caplog.text
