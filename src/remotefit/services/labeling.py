"""Interactive scope annotation; personal verdicts never enter the gold table."""

from datetime import UTC, datetime

import typer
from sqlalchemy import Engine, select
from sqlalchemy.dialects.sqlite import insert

from remotefit.domain.eligibility import EligibilityScope
from remotefit.services.eligibility_config import load_gazetteer
from remotefit.store.assessments import canonical
from remotefit.store.models import gold_jobs, jobs


def label_job(engine: Engine, job_id: int | None) -> None:
    statement = select(jobs).where(jobs.c.closed_at.is_(None), jobs.c.suppressed_at.is_(None))
    if job_id is not None:
        statement = statement.where(jobs.c.id == job_id)
    else:
        statement = statement.where(~jobs.c.id.in_(select(gold_jobs.c.job_id)))
    with engine.connect() as conn:
        row = conn.execute(statement.order_by(jobs.c.id).limit(1)).mappings().first()
    if row is None:
        raise typer.BadParameter("No available job to label")
    typer.echo(
        f"{row['id']}: {row['title']}\n{row['location_raw']}\n"
        f"{row['url']}\n\n{row['description_text']}"
    )
    kind = typer.prompt(
        "Scope: worldwide / regions / countries / timezone / unknown", default="unknown"
    )
    gazetteer = load_gazetteer()
    regions = set()
    countries = set()
    low = high = None
    approximate = False
    if kind in {"regions", "countries"}:
        regions = set(
            typer.prompt("Region codes, comma-separated (empty for none)", default="")
            .upper()
            .replace(" ", "")
            .split(",")
        ) - {""}
        if not regions <= gazetteer.regions.keys():
            raise typer.BadParameter("Unknown region code")
        countries = gazetteer.countries_in(
            typer.prompt("Countries, names or ISO codes", default=""), location=True
        )
    if kind == "timezone":
        approximate = typer.confirm("Approximate/unspecified overlap only?", default=False)
        if not approximate:
            low = typer.prompt("Minimum UTC offset", type=float)
            high = typer.prompt("Maximum UTC offset", type=float)
    excluded = gazetteer.countries_in(
        typer.prompt("Excluded countries (empty for none)", default=""), location=True
    )
    scope = EligibilityScope.model_validate(
        dict(
            kind=kind,
            regions=regions,
            countries=gazetteer.expand(regions, countries),
            excluded_countries=excluded,
            utc_offset_min=low,
            utc_offset_max=high,
            timezone_approximate=approximate,
        )
    )
    if kind in {"countries", "regions"} and not scope.countries:
        raise typer.BadParameter("Specify at least one allowed country or region")
    typer.echo(canonical(scope))
    if not typer.confirm("Save this true scope?", default=True):
        return
    data = dict(
        job_id=row["id"],
        true_scope_json=canonical(scope),
        labeled_by=None,
        labeled_at=datetime.now(UTC).isoformat(),
    )
    with engine.begin() as conn:
        conn.execute(
            insert(gold_jobs)
            .values(**data)
            .on_conflict_do_update(index_elements=["job_id"], set_=data)
        )
    typer.echo("Scope saved.")
