"""Operational CLI; later phases register commands as their behavior lands."""

import typer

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


if __name__ == "__main__":
    app()
