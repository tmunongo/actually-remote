# Actually Remote

A local workspace for finding globally available remote jobs and preparing
applications you can edit before sending. Browse employer ATS boards, keep your
career history and achievement bank, generate tailored documents with Gemini, Groq, or
a local model in LM Studio, and export a résumé and cover letter as PDFs.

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

Open **http://localhost:8000**. The launcher applies migrations and binds to
loopback. Configuration defaults work without a `.env`; `.env.example` lists the
optional local settings. SQLite and personal files live in the ignored `data/`
directory. Existing catalogues and saved work are retained.

The app fetches employer boards automatically on first launch, then every eight
hours while it is running. A stale catalogue refreshes on startup; restarting a
fresh catalogue preserves its schedule. The search page shows the last fetch,
progress and unavailable boards. Reload the search results to see newly fetched
jobs. Failed or partial fetches retry after 15 minutes; existing listings remain
available. Jobs disappear only after two complete successful fetches omit them.

Select a column heading to sort all matching jobs. Select it again to reverse the
order. Pay groups listings by currency and pay period, then sorts by the top of
the posted range. Jobs without comparable pay appear last.

Applied search text, filters and sort order are remembered in this browser's local
storage and restored when you return to Jobs. Explicit search URLs take precedence.
Removing a filter or resetting to remote jobs also updates the remembered filters.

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
the next launch catches up when due. Docker Compose starts the same timer in
the web container automatically.

The catalogue also follows the latest monthly **Ask HN: Who is hiring?** thread.
Each employer post appears as one listing, even when it mentions several roles.
Choose **Hacker News** in the Source filter and open the original comment for
application instructions. When a new thread appears, refreshes follow it and
the previous month's posts leave search after two successful refreshes.
To refresh just this source, run `uv run remotefit ingest --source hn`.

Greenhouse, Lever and Ashby boards are read through their public APIs. You can
also import a supported ATS board through the app or paste any job description
when creating an application. No employer application is submitted automatically.

To audit the catalogue for a specific country and time zone without changing
your profile:

```sh
uv run python scripts/audit_catalog.py --country ZW --utc-offset 2 --tolerance 4
```

This reports remote jobs by eligibility label, confirmed/likely matches by
employer and role, the first page, and board coverage.

## Prepare an application

1. Open **Career**. Import a base résumé and a longer achievement document as
   Markdown, review the extracted facts and any date conflicts, then save.
   Add/edit roles, projects, education, skills and as many achievements as useful.
   Choose which entries belong in the concise base résumé separately from the
   wider bank. Exclude achievements that should not be sent to the writer.
2. Open **Settings**, choose your AI provider and model, then save. The selection
   applies to document generation, fitting and job matching. Each provider remembers
   its own model and credentials.
   - **Gemini** uses your Google API key and defaults to Gemini 4 Hydrogen.
   - **Groq** uses your [Groq API key](https://console.groq.com/keys). Choose
     GPT-OSS 120B or 20B. Both support [structured responses](https://console.groq.com/docs/structured-outputs).
   - **LM Studio** uses the server on your machine. Load Gemma or another model
     that supports structured output, start the server in the **Developer** tab,
     and copy its exact API identifier into Settings. For Gemma 2, keep `gemma-2`
     in any custom model name so the app uses its user-only prompt format.
     Enter an API token if your server requires authentication.
     See [LM Studio’s structured output guide](https://lmstudio.ai/docs/developer/openai-compat/structured-output).

   For a native install, keep LM Studio on loopback (`http://127.0.0.1:1234/v1`).
   Docker Compose connects to `http://host.docker.internal:1234/v1`. In LM Studio’s
   **Developer → Server Settings**, enable **Serve on Local Network** or bind the
   server to a host address the container can reach. When widening the listener,
   enable **Require Authentication** and enter the token in the app’s Settings,
   or restrict access to the container with a firewall. For a different address,
   set `LM_STUDIO_BASE_URL` to the reachable API base URL and restart the app.
   See [LM Studio’s server settings](https://lmstudio.ai/docs/developer/core/server/settings).
3. Click **Generate application** on a job, or create an application from a pasted
   description. The full stored description is used, rather than the public excerpt.
4. Edit the Markdown beside the PDF preview. Edits autosave with revision history;
   a normal Save button also works without JavaScript. Use **Version history** at
   the top of the editor and **View version** to open an earlier résumé and cover
   letter together. You can download that version or choose **Use this version**
   to make a restored copy current.
5. Review the measured page count and source achievements, then download either
   PDF or both in a ZIP. Open the employer’s application page and mark the job
   applied when you have actually applied.

The bank is separate from the short résumé: the selected model chooses relevant achievements
and lightly adapts their wording. Contact details, employers, titles, dates and
education come from your saved facts. Generated wording still needs your review.

Open a job and choose **Calculate match** to rate its fit with your saved career
profile out of 100, with strengths and gaps. This uses your selected provider and model
only when requested; browsing and opening jobs never generate ratings.
Saved ratings are reused until the career facts, job description, provider or model change.
Career fit is separate from remote hiring eligibility and is not a hiring prediction.

Initial generation targets a substantial page with fixed 11-point typography.
It measures both page count and the fraction of printable height used, with at
most two extra layout passes: adding unused relevant evidence when the page is
sparse, or tightening content when it overflows. The best-fitting candidate is
kept, and remaining underfill or overflow is reported. Later generation and
**Fit to one page** produce separate candidates for review. They never silently
replace manual edits. Multi-page export requires an explicit choice.

If generation fails, its status explains the selected model, provider HTTP error
or request timeout, and what to try next. **Retry generation** (or **Retry fitting**)
uses your current provider and model. Failed requests are never retried automatically;
saved edits remain intact. Invalid document responses, unsupported achievement
claims and PDF rendering failures have separate messages.

To stage existing files from the command line:

```sh
uv run remotefit career-import /path/to/resume.md /path/to/master_achievements.md
```

Then review the proposal at `/career`. Originals stay untouched; this project
has no runtime dependency on the original `resume-markdown` checkout.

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

For optional local containers, run `docker compose up --build`; the published
port is bound to `127.0.0.1`. Old Kamal/public-launch documents describe the
superseded hosted design and are not the current installation workflow.

## Third-party notices

The document renderer and résumé stylesheet are adapted from
[Mike Lee Williams’s resume-markdown](https://github.com/mikepqr/resume-markdown),
including this workspace’s fork. Its full MIT copyright and licence notice is
bundled with the adapted assets at
[`src/remotefit/documents/assets/resume-markdown-LICENSE.txt`](src/remotefit/documents/assets/resume-markdown-LICENSE.txt).
Modifications include sanitization, isolated rendering, pagination, editing and
application integration. Bundled IBM Plex fonts retain their SIL OFL notice;
HTMX retains its own notice.
