# Decisions

## 0001 — Product name and stable internal package

The human selected **Actually Remote**. The project directory and distribution
are `actually-remote`; retain `remotefit` as the Python package and CLI from the
plan so its module paths and documented commands remain applicable. Also expose
`actually-remote` as a CLI alias. The production domain is unresolved and not
needed for local development; BASE_URL defaults to localhost in dev.

## 0002 — Environment settings and production guards

Use explicit environment variables without automatic dotenv loading. Production
requires an HTTPS origin, a non-default secret of at least 32 characters, SMTP
configuration, and no dev autologin or console mailer. Dev shortcuts remain
unavailable in production even if configured as an empty string.

## 0003 — SQLite STRICT and immutable baseline

Use SQLAlchemy 2 Core Table models for this data-oriented repository layer;
repository methods will enforce user_id scoping. SQLite STRICT supports TEXT,
INTEGER, REAL and BLOB, so JSON and timestamps use TEXT, and booleans use checked
INTEGERs. Alembic contains frozen DDL rather than importing evolving models.
The baseline includes all specified account and catalog tables, plus contentless
FTS5. Search-maintenance triggers belong to P3 alongside the tested SearchIndex
implementation, since contentless FTS requires explicit old values on deletion.

Account-owned rows cascade on deletion; retained audit and gold-label references
are set to NULL so those records do not block deletion. P2 must ensure audit
metadata never retains personal identifiers.

## 0004 — Dependency staging and milestone gates

P0 declares only its runtime dependencies and check tools. Additional packages
are added with uv in their owning phases, reducing unused dependencies. `just`
is available as the uv-managed `rust-just` development tool because the host has
no system `just`. The ADR log lives in this file as explicitly requested.

Package downloads failed because the sandbox cannot resolve pypi.org. Use a
writable UV_CACHE_DIR if the default user cache is read-only. No dependency lock
is fabricated, no incomplete check is marked passed, and P1 cannot start until
P0's installed CLI and complete checks pass.

## 0005 — Preserve an explicitly incomplete scaffold checkpoint

The human reiterated committing at milestones. Preserve the implemented scaffold
and the passing available checks in a checkpoint commit, while explicitly
leaving P0's gate pending. This allows resumption without confusing a commit
with certification that unavailable uv/type-check checks passed. Later phase
work remains gated.

## 0006 — Explicit type-check environment

Pyright uses the project's `.venv` via venvPath/venv settings. Calling its
launcher directly otherwise selected the host interpreter and incorrectly
reported all installed dependencies missing. The uv lockfile is now generated
and committed; the original dependency blocker is resolved.

## 0007 — P1 source policy and seed provenance

The human approved the audited remoteintech and established-remote lists, and
excerpt display with attribution/original links where ingestion is permitted
but full republication rights are unclear. `config/sources.yaml` records this;
only the three audited ATS adapters are enabled. Working Nomads is excluded
because its terms prohibit competitive use. Recruitee's upcoming required
careers token changes its feasibility; defer it rather than implement an
anonymous adapter based on stale examples.

Seeds retain factual names, websites and per-entry source permalinks. Preserve
the remoteintech license verbatim; do not copy unlicensed commentary from the
established list. Manually entered board candidates remain explicitly unverified
until a populated public feed is checked; source-list membership alone never
implies remote eligibility or current jobs. No employer HTML is crawled in P1.

## 0008 — Complete snapshots and conservative closure

Add board ownership and a missing-run counter to jobs, conditional response
metadata to boards, and a small compressed board-response journal. The journal
retains the last three responses before parsing, including malformed snapshots,
so a parse failure can be investigated without refetching. Job payloads retain
the last three observations separately. External IDs are board-prefixed to avoid
collisions between tenants of an ATS.

All board responses must be fetched and normalized before closure. If any board
fails, even successful boards do not advance absence counters or close jobs in
that run. This is stricter than board-local reconciliation, protecting the
network-interruption acceptance criterion at the cost of closure freshness.
Repeated successful absence closes a job after two runs; a failed response,
redirect, schema mismatch, truncated body or parse error never counts as absence.
A 304 reuses only a previously committed complete snapshot. No write transaction
spans a network request. CLI uses BASE_URL/contact as the crawler contact URL;
localhost explicitly identifies development use until the P0 domain is selected.

## 0009 — Parser/network seam and staged pipeline

Adapters expose pure `list_jobs(board, payload)` and `normalize(raw)` functions;
the centralized async transport owns HTTP, size/time limits, per-host concurrency,
conditional requests and retries. This small protocol variation from the plan
makes malformed/partial snapshot detection independently testable and keeps
all three adapters on one transport policy. Only fixed API hosts with validated
board tokens are requested; redirects are rejected. Variable-host fetches and
safe_fetch remain P5/P6 work. P1 stops after normalized upsert; search indexing
lands in P3 and eligibility extraction/assessment/projection in P4.

Use selectolax's maintained Lexbor backend: selectolax 1.0 removed its old
`parser.HTMLParser` backend. Captured fixtures preserve complete original job
records (first three per board); the Greenhouse total is adjusted to sample size
and that sampling transformation is recorded in each metadata file.

## 0010 — Retry cooldowns do not block reprocessing

Cache HTTP 403/404/410 board failures for 24 hours using company_ats.retry_at.
This is a network scheduling hint only: it never closes jobs, advances absence
counters, discards raw data or prevents offline reparse. A successful fetch
clears the hint. Ingest selects due boards; reparse deliberately selects all
unsuppressed boards, regardless of their next network retry. Failed candidate
boards remain documented rather than being deleted to make the run look clean.

## 0011 — Python 3.15 minimum

The human requires Python 3.15 or newer. Set requires-python to >=3.15, pin local
uv development to the 3.15 series, and align Ruff/Pyright targets with 3.15.
Regenerate the uv lockfile and recreate the environment using Python 3.15.2.
`just check` passes lint, formatting, type checking and all 64 tests under that
interpreter. Earlier reports mentioning Python 3.12 describe historical runs,
not the current supported runtime.
