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

**P0 scaffold implemented; acceptance blocked on dependency installation.**
The environment cannot resolve `pypi.org`; `uv sync`, the installed CLI and the
complete `just check` cannot yet be verified. No later phase has started.
See [implementation status](docs/implementation.md) and [decisions](docs/decisions.md).
Do not deploy this scaffold as the public product.

Dependencies are added as phases need them. Use `uv add` and commit `uv.lock`
when network access permits resolving dependencies. Never use pip or
requirements.txt. Commands for later phases will be registered when implemented;
the scaffold does not pretend to ingest jobs or provide authentication.
