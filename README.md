# Actually Remote

[![Checks](https://github.com/tmunongo/actually-remote/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/tmunongo/actually-remote/actions/workflows/check.yml)
[![Python 3.15+](https://img.shields.io/badge/Python-3.15%2B-3776ab)](pyproject.toml)
[![Database: SQLite](https://img.shields.io/badge/Database-SQLite-205e4d)](#local-data-and-credentials)

Find remote jobs that hire where you live. Read the location requirements, track
the roles you care about, and tailor a résumé and cover letter in one local workspace.

![Jobs workspace with sample listings showing worldwide and region-restricted roles, advertised pay, and the eligibility explanation for a selected job.](docs/images/job-search.png)

## Features

- **Search across job boards.** Browse Greenhouse, Lever, Ashby, and Hacker News. Filter by role, seniority, pay, and location, then save a search to revisit it.
- **Check hiring eligibility.** See how a posting’s location rules line up with your country, work authorization, and time zone. Open the evidence behind each estimate.
- **Track applications.** Save promising roles, add private notes, and mark jobs as applied or hidden.
- **Build a career profile.** Import Markdown or enter roles, projects, education, and achievements by hand. Choose what goes on your base résumé and what’s available for tailoring.
- **Compare your experience with a role.** Request a fit score, strengths, and gaps using Gemini, Groq, or a local model in LM Studio.
- **Prepare application documents.** Generate a résumé and cover letter, edit Markdown beside a PDF preview, restore earlier versions, and export either PDF or both in a ZIP.

## Run locally

Requires Python 3.15+, [uv](https://docs.astral.sh/uv/), and Pango for PDF rendering.
There is no Node build step, account, email provider or hosted service to configure.

On macOS, install the PDF system libraries with `brew install pango`. On Debian
or Ubuntu, install `libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fontconfig`.
The app uses bundled fonts and does not need Chrome for PDF export.

```sh
uv sync
uv run remotefit serve
```

Open [localhost:8000](http://localhost:8000). The launcher applies database
migrations and binds to loopback. SQLite and personal files live in the ignored
`data/` directory. The defaults work on first launch. See [.env.example](.env.example)
for optional settings.

For a local container, run `docker compose up --build`. Compose binds the
published port to `127.0.0.1` and runs the refresh timer in the web container.

## Browse jobs

The catalogue reads Greenhouse, Lever, and Ashby through their public APIs.
It also follows the latest monthly **Ask HN: Who is hiring?** thread. Each
employer comment appears as one listing, with a link to the original application
instructions. You can also import a supported ATS board through the app.

Select a column heading to sort all matching jobs. Select it again to reverse the
order. Pay groups listings by currency and pay period, then sorts by the top of
the posted range. Jobs without comparable pay appear last.

The browser remembers your search text, filters, and sort order when you return to
Jobs. Opening an explicit search URL uses its filters. Removing a filter or
resetting to remote jobs also updates the remembered search.

### Refresh the catalogue

The app fetches employer boards automatically on first launch, then every eight
hours while it is running. A stale catalogue refreshes on startup; restarting a
fresh catalogue preserves its schedule. The search page shows the last fetch,
progress and unavailable boards. Reload the search results to see newly fetched
jobs. Failed or partial fetches retry after 15 minutes; existing listings remain
available. Jobs disappear only after two complete successful fetches omit them.

Choose **Refetch jobs** on the Jobs page to fetch fresh listings from all sources.
It works with automatic refresh turned off and retries boards in the local cooldown.
The list updates when the fetch finishes, using your current filters and sort.
You can also force a fresh fetch from the command line.

```sh
uv run remotefit ingest --force
```

Set `INGEST_INTERVAL_HOURS` (6–12, default 8) to change the interval. Set
`AUTO_INGEST=false` to disable the app's timer, for example for offline use.
For a timer independent of the web process, run `uv run remotefit worker`.
Both timers share a database lock so only one schedule runs. Manual fetches and
imports also share a writer lock. A stopped computer or app cannot fetch jobs;
the next launch catches up when due.

To refresh only Hacker News, run `uv run remotefit ingest --source hn`. When
a new thread appears, the previous month’s posts leave search after two
successful refreshes.

To audit eligibility for a specific country and time zone, pass them on the
command line. For example, this checks Zimbabwe at UTC+2 with a four-hour tolerance.

```sh
uv run python scripts/audit_catalog.py --country ZW --utc-offset 2 --tolerance 4
```

This reports remote jobs by eligibility label, confirmed/likely matches by
employer and role, the first page, and board coverage.

## Prepare an application

1. In **Career**, enter your experience or import a résumé and achievement bank
   from Markdown. Review any date conflicts and choose which entries to include
   in your base résumé and which achievements to make available for tailoring.
2. In **Settings**, choose a provider and model for matching, writing, and page fitting.
   Each provider remembers its own model and credentials.
3. Open a job and select **Generate application**, or paste a job description to
   start an application yourself. The writer uses the full description, selects
   relevant achievements, and draws names, titles, dates, and education from your saved facts.
4. Edit the résumé and cover letter beside the PDF preview. Changes autosave.
   **Version history** lets you open, download, or restore an earlier pair of
   documents. A **Save** button is available when JavaScript is off.
5. Check the wording, source achievements, and page count. Download either PDF
   or both in a ZIP, apply on the employer’s site, then mark the job **Applied**.

You can also stage a Markdown import from the command line and review it in **Career**.

```sh
uv run remotefit career-import /path/to/resume.md /path/to/master_achievements.md
```

### Writing providers

| Provider | Setup |
| --- | --- |
| Gemini | Enter your Google API key and choose a model. The default is Gemini 4 Hydrogen. |
| Groq | Enter your Groq API key and choose GPT-OSS 120B or 20B. [Get a key](https://console.groq.com/keys) · [Structured outputs](https://console.groq.com/docs/structured-outputs) |
| LM Studio | Load a model that supports structured output and start the server in the **Developer** tab. Copy its exact API identifier into Settings. Enter a token if the server requires authentication. [Structured output guide](https://lmstudio.ai/docs/developer/openai-compat/structured-output) |

For a native install, the app connects to LM Studio at `http://127.0.0.1:1234/v1` by default.
For Gemma 2, keep `gemma-2` in custom model names so the app selects the correct
prompt format.

Docker Compose connects to `http://host.docker.internal:1234/v1`. In LM Studio’s
**Developer → Server Settings**, enable **Serve on Local Network** or bind the
server to a host address the container can reach. When widening the listener,
enable **Require Authentication** and enter the token in the app, or restrict
access to the container with a firewall. To use another address, set
`LM_STUDIO_BASE_URL` and restart the app. [LM Studio server settings](https://lmstudio.ai/docs/developer/core/server/settings)

### Match scores and page fitting

Choose **Calculate match** on a job to compare its requirements with your career
profile. Your provider returns a score out of 100, strengths, and gaps. The app
reuses that rating until the career facts, job description, provider, or model change.

The first draft targets one page at 11 points. The app measures how much printable
space it uses and can make two more passes to add relevant evidence or tighten the
wording. It keeps the best fit and reports spare space or overflow. **Fit to one
page** and later generations produce candidates for review. You can also choose
to export a multi-page résumé.

If generation fails, the status identifies the model and the problem, such as a
provider timeout, an unsupported claim, or a PDF rendering error. Use **Retry
generation** or **Retry fitting** to try again with your current settings.

## Local data and credentials

Provider credentials are encrypted separately in SQLite using the private 32-byte
key file at `data/.credentials.key` beside the database. Keep this file when
moving or restoring the database. You can also enter replacement keys in Settings.
Document snapshots, logs, and JSON exports exclude provider credentials.

Generation, fitting, and match calculation send the necessary career and job
information only to the provider you selected. Gemini requests disable interaction
storage with `store=false`. LM Studio requests go directly from the app to the
configured server. Browsing, editing, and exporting PDFs work offline.

For a complete local backup, stop the app and copy the database directory,
including the hidden credential key. The database also contains document
revisions and original import sources. Hiring preferences provide a JSON data
export, excluding saved provider credentials. Historical encrypted backup tools
remain available; their independent `BACKUP_KEY` is separate from the provider
credential key.

The app rejects multiple legacy account owners rather than merging private work.
Export the desired legacy workspace before converting such a database. A fresh
installation creates one internal owner only for existing schema compatibility;
there is no sign-in flow.

## Checks

```sh
uv run just check
uv run just browser-check
```

Browser checks use isolated synthetic data and a fake writer. They require local
Chrome, `CHROME_PATH`, or `uv run playwright install chromium`. The automated
suite makes no live model calls. Acceptance evidence for the five implementation
epochs is in [docs/local-epochs.md](docs/local-epochs.md).

Older Kamal and public-launch documents describe the former hosted design.

## Third-party notices

The document renderer and résumé stylesheet are adapted from
[Mike Lee Williams’s resume-markdown](https://github.com/mikepqr/resume-markdown),
including this workspace’s fork. Its full MIT copyright and licence notice is
bundled with the adapted assets at
[`src/remotefit/documents/assets/resume-markdown-LICENSE.txt`](src/remotefit/documents/assets/resume-markdown-LICENSE.txt).
Modifications include sanitization, isolated rendering, pagination, editing and
application integration. Bundled IBM Plex fonts retain their SIL OFL notice;
HTMX retains its own notice.
