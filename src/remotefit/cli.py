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
    """Migrate and run the local workspace on the loopback interface."""
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise typer.BadParameter("The local workspace must bind to a loopback address")
    migrate()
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


@app.command("reassess")
def reassess_command(
    all_jobs: bool = typer.Option(False, "--all"), source: str | None = None
) -> None:
    """Rebuild eligibility facts and projections from stored jobs, without requests."""
    from remotefit.services.assessment import reassess

    if not all_jobs and not source:
        raise typer.BadParameter("Choose --all or --source")
    engine = build_engine(Settings().database_url)
    try:
        typer.echo(json.dumps(reassess(engine, source), sort_keys=True))
    finally:
        engine.dispose()


@app.command("report")
def report_command(gold: Path = Path("tests/gold/jobs.jsonl"), output: Path | None = None) -> None:
    """Report scope accuracy, cross-audience precision, Brier score and deciles."""
    from remotefit.services.evaluation import report

    result = json.dumps(report(gold), indent=2, sort_keys=True)
    if output:
        output.write_text(result + "\n")
    else:
        typer.echo(result)


@app.command("label")
def label_command(job_id: int | None = None) -> None:
    """Human-label a stored posting's true scope, never a per-country verdict."""
    from remotefit.services.labeling import label_job

    engine = build_engine(Settings().database_url)
    try:
        label_job(engine, job_id)
    finally:
        engine.dispose()


@app.command("backup")
def backup_command() -> None:
    """Make an encrypted online SQLite backup; BACKUP_KEY never appears in arguments."""
    from remotefit.ops.backup import backup, prune

    settings = Settings()
    if not settings.backup_key:
        raise typer.BadParameter("Set BACKUP_KEY to a separate 32-byte base64 key")
    try:
        archive = backup(
            settings.database_url, settings.backup_directory, settings.backup_key.get_secret_value()
        )
        prune(settings.backup_directory)
        typer.echo(f"Encrypted backup created: {archive.name}")
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from None


@app.command("restore")
def restore_command(archive: Path, destination: Path) -> None:
    """Restore into a NEW file; never overwrite the active database."""
    from remotefit.ops.backup import restore

    settings = Settings()
    if not settings.backup_key:
        raise typer.BadParameter("Set BACKUP_KEY before restoring")
    try:
        restore(archive, destination, settings.backup_key.get_secret_value())
        typer.echo("Restored a new database; all sessions and sign-in tokens revoked.")
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from None


@app.command("import-url")
def import_url_command(url: str, user_id: int) -> None:
    """Verify a recognized ATS URL on behalf of an existing account."""
    from sqlalchemy import select

    from remotefit.auth.rate_limit import MemoryRateLimiter
    from remotefit.services.importing import ImportService
    from remotefit.store.models import users

    settings = Settings()
    engine = build_engine(settings.database_url)
    try:
        with engine.connect() as conn:
            if (
                conn.execute(
                    select(users.c.id).where(users.c.id == user_id, users.c.status == "active")
                ).scalar_one_or_none()
                is None
            ):
                raise typer.BadParameter("Choose an existing active user ID")
        service = ImportService(
            engine,
            MemoryRateLimiter(settings.secret_key.get_secret_value()),
            f"ActuallyRemote/0.1 (+{settings.base_url}/contact)",
        )
        typer.echo(json.dumps(asyncio.run(service.import_url(user_id, url)), sort_keys=True))
    finally:
        engine.dispose()


@app.command("worker")
def worker_command(role: str = "ingest", once: bool = False) -> None:
    """Run the single-writer ingestion timer or daily encrypted backup timer."""
    from remotefit.ops.worker import run

    if role not in {"ingest", "backup"}:
        raise typer.BadParameter("Role must be ingest or backup")
    run(role, once=once)


@app.command("production-serve")
def production_serve() -> None:
    """One Uvicorn worker; exact trusted proxy IPs, no raw request-line logs."""
    import uvicorn

    settings = Settings()
    if settings.environment != "prod":
        raise typer.BadParameter("production-serve requires REMOTEFIT_ENV=prod; use serve locally")
    uvicorn.run(
        "remotefit.web.app:create_app",
        factory=True,
        host="0.0.0.0",
        port=8000,
        workers=1,
        proxy_headers=True,
        forwarded_allow_ips=settings.trusted_proxy_ips,
        access_log=False,
    )


if __name__ == "__main__":
    app()


@app.command("career-import")
def career_import(resume: Path, achievements: Path) -> None:
    """Stage local Markdown files for review at /career; originals stay untouched."""
    from remotefit.career.importing import import_career
    from remotefit.career.store import CareerStore
    from remotefit.services.workspace import LocalWorkspace

    migrate()
    engine = build_engine(Settings().database_url)
    try:
        proposal = import_career(resume.read_text(), achievements.read_text())
        CareerStore(engine).stage(LocalWorkspace(engine).owner().id, proposal)
        typer.echo("Import staged. Open /career to review facts and save.")
    finally:
        engine.dispose()
