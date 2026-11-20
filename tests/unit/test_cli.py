from typer.testing import CliRunner

from remotefit.cli import app


def test_help():
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "Actually Remote" in result.stdout
    assert "db-upgrade" in result.stdout


def test_db_upgrade(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/cli.db")
    result = CliRunner().invoke(app, ["db-upgrade"])
    assert result.exit_code == 0, result.output


def test_label_and_reassessment_are_offline_and_scope_based(tmp_path, monkeypatch):
    import json

    from sqlalchemy import select

    from remotefit.store.database import build_engine
    from remotefit.store.migrate import migrate
    from remotefit.store.models import companies, gold_jobs, jobs

    url = f"sqlite:///{tmp_path}/label.db"
    monkeypatch.setenv("DATABASE_URL", url)
    migrate()
    engine = build_engine(url)
    with engine.begin() as conn:
        conn.execute(
            companies.insert().values(id=1, name="Example", slug="example", first_seen_at="now")
        )
        conn.execute(
            jobs.insert().values(
                id=1,
                company_id=1,
                source="lever",
                external_id="1",
                url="https://example.invalid/job",
                title="Engineer",
                description_text="Work from anywhere",
                location_raw="Worldwide",
                first_seen_at="now",
                last_seen_at="now",
                content_hash="one",
            )
        )
    runner = CliRunner()
    result = runner.invoke(app, ["label", "--job-id", "1"], input="worldwide\n\ny\n")
    assert result.exit_code == 0, result.output
    with engine.connect() as conn:
        assert (
            json.loads(conn.execute(select(gold_jobs.c.true_scope_json)).scalar_one())["kind"]
            == "worldwide"
        )
    first = runner.invoke(app, ["reassess", "--all"])
    second = runner.invoke(app, ["reassess", "--all"])
    assert first.exit_code == second.exit_code == 0
    assert json.loads(first.output)["changed"] == 1
    assert json.loads(second.output)["changed"] == 0
    assert runner.invoke(app, ["reassess"]).exit_code != 0
    engine.dispose()


def test_production_server_refuses_development_settings(monkeypatch):
    def must_not_bind(*args, **kwargs):
        raise AssertionError("Production command must not bind a socket with development settings")

    monkeypatch.setattr("uvicorn.run", must_not_bind)
    result = CliRunner().invoke(app, ["production-serve"])
    assert result.exit_code == 2
    assert "requires REMOTEFIT_ENV=prod" in result.output
