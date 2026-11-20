"""Operational CLI; later phases register commands as their behavior lands."""

import asyncio
import json
from pathlib import Path

import typer

from remotefit.settings import Settings
from remotefit.store.database import build_engine
from remotefit.store.migrate import migrate

app = typer.Typer(
    help="Actually Remote — live ATS jobs and evidence-based eligibility.", no_args_is_help=True
)


@app.command()
def db_upgrade() -> None:
    """Apply database migrations. Never creates accounts or fetches jobs."""
    migrate()
    typer.echo("Database migrated to head.")


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Run the development web server (migrate the database first)."""
    import uvicorn

    uvicorn.run(
        "remotefit.web.app:create_app", factory=True, host=host, port=port, proxy_headers=False
    )


@app.command("ingest")
def ingest_command(
    source: str | None = None,
    seeds: Path = Path("config/seeds/companies.csv"),
) -> None:
    """Seed companies and fetch complete snapshots from audited public ATS APIs."""
    from remotefit.ingest.pipeline import ingest
    from remotefit.store.catalog import seed_companies

    if source not in {None, "greenhouse", "lever", "ashby"}:
        raise typer.BadParameter("Source must be greenhouse, lever, or ashby")
    settings = Settings()
    engine = build_engine(settings.database_url)
    try:
        seed_companies(engine, seeds)
        report = asyncio.run(
            ingest(
                engine,
                source=source,
                user_agent=f"ActuallyRemote/0.1 (+{settings.base_url.rstrip('/')}/contact)",
            )
        )
        typer.echo(json.dumps(report, sort_keys=True))
        if report["errors"]:
            raise typer.Exit(1)
    finally:
        engine.dispose()


@app.command()
def reparse(source: str) -> None:
    """Re-normalize stored raw jobs for a source, without fetching or closing."""
    from remotefit.ingest.reprocess import reparse as run_reparse

    if source not in {"greenhouse", "lever", "ashby"}:
        raise typer.BadParameter("Source must be greenhouse, lever, or ashby")
    engine = build_engine(Settings().database_url)
    try:
        typer.echo(f"Reparsed {run_reparse(engine, source)} jobs.")
    finally:
        engine.dispose()


@app.command("create-admin")
def create_admin(email: str) -> None:
    """Grant administrator access. Email ownership still requires magic-link sign-in."""
    from remotefit.auth.repository import AuthStore

    engine = build_engine(Settings().database_url)
    try:
        AuthStore(engine).create_admin(email)
        typer.echo("Administrator access configured.")
    finally:
        engine.dispose()


@app.command("purge-expired")
def purge_expired() -> None:
    """Remove expired sessions and expired/used login tokens."""
    from remotefit.auth.repository import AuthStore

    engine = build_engine(Settings().database_url)
    try:
        AuthStore(engine).purge_expired()
        typer.echo("Expired credentials purged.")
    finally:
        engine.dispose()


@app.command("reindex")
def reindex() -> None:
    """Rebuild search and backfill missing title-based navigation hints, without fetching."""
    from remotefit.store.maintenance import reindex as rebuild

    engine = build_engine(Settings().database_url)
    try:
        typer.echo(f"Indexed {rebuild(engine)} jobs.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    app()
