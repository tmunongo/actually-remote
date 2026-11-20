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
