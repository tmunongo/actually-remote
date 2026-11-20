from fastapi.testclient import TestClient

from remotefit.web.app import create_app


def test_health(tmp_path, monkeypatch):
    from remotefit.store.migrate import migrate

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/health.db")
    migrate()
    with TestClient(create_app(), base_url="http://localhost:8000") as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/docs").status_code == 404
