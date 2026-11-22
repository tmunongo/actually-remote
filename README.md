# Actually Remote

A public job search tool that reads employer ATS boards directly and explains
remote hiring eligibility for each viewer. Product name: **Actually Remote**;
Python package and operational CLI: `remotefit`.

## Development

Python 3.15+, [uv](https://docs.astral.sh/uv/), no Node build step.

```sh
uv sync
uv run remotefit --help
uv run remotefit db-upgrade
uv run just check
uv run remotefit serve
```

If `just` is already on your PATH, `just check` works too. Development tools,
including `just`, are declared in the uv development dependency group.
Configuration comes from environment variables and the ignored local `.env`;
see `.env.example` and [Mailtrap setup](docs/identity.md). There is
no personal configuration file. The local SQLite database is gitignored.
Sign-in and profile pages are available locally; `/healthz` remains the health endpoint.

## Implementation status

**P0 complete.** `uv sync`, `uv run remotefit --help`, and `just check` pass.
**P1 complete.** Greenhouse, Lever and Ashby ingestion is implemented; the live
acceptance run stored 4,779 jobs from 51 companies, with zero duplicate groups.
The suite includes lint, formatting, Pyright and 131 tests. See the
[ingestion report](docs/ingestion-report.md) for freshness, source failures and
limits. **P2 complete:** magic links, Mailtrap-compatible SMTP, secure sessions,
profiles/Audience, country selection, export/deletion and admin/cleanup commands.
**P3 complete:** URL-driven search, filters, detail pane, triage, notes and saved
searches. Search and accessibility evidence is in [P3 acceptance](docs/p3-report.md).
P4 adds per-viewer inference and quoted evidence; see [P4 acceptance](docs/p4-report.md).
See [implementation status](docs/implementation.md) and [decisions](docs/decisions.md).
Do not deploy this scaffold as the public product.

Dependencies are added as phases need them. Use `uv add` and commit `uv.lock`
when dependencies change. Never use pip or
requirements.txt. Commands for later phases will be registered when implemented.
The browse UI is available at `/`; the scope column does not yet show personalized eligibility.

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

## Sign-in and profile

Copy `.env.example` to `.env` and fill in your Mailtrap integration settings.
Then run `uv run remotefit serve` and open `http://localhost:8000/signin`.
Mailtrap Sandbox captures the sign-in message in its inbox. If no `.env` is
configured, the development console mailer prints the link locally. See
[identity and security](docs/identity.md) for provider setup, limits and checks.

## Browse and search

```sh
uv run remotefit db-upgrade
uv run remotefit reindex
uv run remotefit serve
```

Open `http://localhost:8000/`. Use the profile to set optional default filters;
all active search state is in the URL. Detail offers Save/Applied/Hide and private
notes after sign-in. `/searches` manages saved searches. Press `?` for shortcuts.
Additional checks: `just browser-check` (local Chrome/Playwright) and
`just benchmark` (isolated 10k-job search fixture).

P4 adds audience-specific eligibility, quoted evidence, label filters and an
inclusive eligibility-ranked default. Your existing profile preference still
controls the lowest label for a fresh search; select **Restricted** to include all.

```sh
uv run remotefit reassess --all
uv run remotefit label --job-id 123
just evaluate
just benchmark-eligibility
```

Reassessment uses stored ATS data and makes no requests. See
[the P4 report](docs/p4-report.md) for development-set metrics and their limits.

P5 deployment preparation targets **Kamal 2** with open sign-up and indexable clean
public job pages. Admin health/takedowns, safe ATS imports, policy pages and encrypted
backup/recovery are implemented. [Deployment and launch checklist](docs/deploy.md)
contains the remaining host/domain/backup decisions; no public deployment is implied.

```sh
just deploy-check
just restore-drill
just container-check
just load-check
```

## Third-party notices

The application document renderer and résumé stylesheet are adapted from
[Mike Lee Williams’s resume-markdown](https://github.com/mikepqr/resume-markdown),
including the local fork’s generation workflow. Its MIT copyright and full
licence are bundled at `src/remotefit/documents/assets/resume-markdown-LICENSE.txt`.
Modifications include local editing, sanitization, pagination and application
integration. Existing vendored fonts and HTMX retain their own notices.
