# Actually Remote

A public job search tool that reads employer ATS boards directly and explains
remote hiring eligibility for each viewer. Product name: **Actually Remote**;
Python package and operational CLI: `remotefit`.

## Development

Python 3.12+, [uv](https://docs.astral.sh/uv/), no Node build step.

```sh
uv sync
uv run remotefit --help
uv run remotefit db-upgrade
uv run just check
uv run remotefit serve
```

If `just` is already on your PATH, `just check` works too. Development tools,
including `just`, are declared in the uv development dependency group.
Configuration is explicit environment variables; see `.env.example`. There is
no personal configuration file. The local SQLite database is gitignored.
`/healthz` is the only HTTP endpoint in P0.

## Implementation status

**P0 complete.** `uv sync`, `uv run remotefit --help`, and `just check` pass.
**P1 complete.** Greenhouse, Lever and Ashby ingestion is implemented; the live
acceptance run stored 4,779 jobs from 51 companies, with zero duplicate groups.
The suite includes lint, formatting, Pyright and 64 tests. See the
[ingestion report](docs/ingestion-report.md) for freshness, source failures and
limits. Identity, browse UI and eligibility are later phases.
See [implementation status](docs/implementation.md) and [decisions](docs/decisions.md).
Do not deploy this scaffold as the public product.

Dependencies are added as phases need them. Use `uv add` and commit `uv.lock`
when dependencies change. Never use pip or
requirements.txt. Commands for later phases will be registered when implemented. Authentication
and public browsing are not implemented yet.

## Ingestion

```sh
uv run remotefit db-upgrade
uv run remotefit ingest
uv run remotefit reparse --source greenhouse
```

Run from the project root so the default seed path resolves. Ingestion uses
fixed, audited public API hosts. No employer HTML is crawled. It records partial
failures, never closes jobs from a failed run, caches unavailable boards, and
retains compressed raw data for local reprocessing. Supply the real contact
origin via BASE_URL before operating a public crawler.
