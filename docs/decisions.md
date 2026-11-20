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

## 0012 — Magic links, Mailtrap and operational dotenv

The human selected magic links only and will configure Mailtrap using `.env`.
Enable pydantic-settings dotenv loading, with process environment precedence,
superseding ADR 0002's no-dotenv choice. The ignored file contains only operational
settings, never personal profile preferences. SMTP supports STARTTLS/implicit
TLS without plaintext fallback; missing SMTP host/sender fails configuration.
Sandbox captures messages; verified live sending credentials are a separate
provider setting. No credentials are supplied or committed by the agent.

## 0013 — Credential bootstrap and personal-data isolation

Authentication must find identity from an email token or session hash before a
user_id exists. Keep that unavoidable bootstrap in auth/repository.py, with no
unauthenticated personal-data lookup routes. Every personal repository operation
requires user_id and constrains its queries accordingly. Login token consumption
and session creation are one short transaction; magic-link GETs never consume
credentials. New logins revoke the browser's old session and rotate the ID.

Anonymous CSRF uses a timed signed token plus same-origin checks rather than an
extra cookie or anonymous session row. Authenticated CSRF uses the session token.
This preserves the two-functional-cookie requirement. Account deletion also
removes email-matched pending login tokens because those rows lack a user FK.
User-attributed audit rows are deleted; only an identity-free deletion event is
retained. Catalog data and anonymized gold labels remain independent.

## 0014 — CSP-compatible templates, assets and logs

JinjaX 0.68 copies the supplied autoescape setting, so enable it explicitly for
all .jinja components. Render whole pages through the catalog to finalize external
CSS assets; serialize each shared catalog render so concurrent requests cannot
interleave asset collection. Serve only CSS from the component asset directory.
HTMX 2.0.11 disables indicator-style injection as well as evaluation/script
swapping/external requests; disable history cache for personal content. Fonts
and HTMX are self-hosted with pinned provenance, hashes and license notices.

Uvicorn request-line logging is disabled since magic links carry query tokens.
Caught request failures log only a category/type, not exception text or tracebacks
that could contain personal data. All response classes receive security headers,
including errors; sign-in uses no-referrer and account content no-store.

## 0015 — Bounded single-worker rate limiter

Use the plan's permitted in-process limiter with hashed HMAC keys, a bounded map
and token refill. It protects email requests and confirmations now; import,
reports and search will use the same interface in their phases. P2 runs one
worker. Multiple-worker deployment must introduce a shared limiter in P5 so the
limits do not multiply by worker count. Forwarded client IPs are trusted only
from configured proxy IPs and parsed from the trusted end of the chain.

## 0016 — Contentless FTS lifecycle and literal-word search

Keep the planned contentless FTS5 table behind SearchIndex. Migration 0004
backfills it and maintains exact-old-value deletes/inserts for job changes,
company renames and company ownership changes. Weight physical columns as
10/5/1/2 (title/company/description/tags). Quote Unicode words and combine them
with AND instead of exposing expert FTS operators; malformed punctuation cannot
become query syntax or SQL. Keyset cursors are signed and bound to normalized
filters and viewer identity, with deterministic ID tie-breaks. A changing live
corpus can still change relevance ranks between requests; refresh starts a new
view rather than claiming a cross-request database snapshot.

## 0017 — Honest salary and title hints for navigation

Salary minimum/sort require an explicit currency and known annual period; ranges
qualify if their upper bound can reach the minimum. Do not compare different
currencies or hourly/annual amounts. Missing posted dates use first-seen dates
and are labelled Seen. Add pure title-based role/seniority hints for filter
navigation and backfill only missing hints via reindex; they are not eligibility
signals or authoritative seniority claims. Optional saved profile pre-filters
seed a fresh entry, after which the explicit URL controls search state.

## 0018 — Scope-only UI and early display-policy enforcement

P3 shows stored scope text, defaulting to Unspecified, without invented viewer
labels/probabilities or silently applying the P4 default label. Enforce the
audited source display policy in the first public description component now,
ahead of P5. Unknown policies are link-only; default ATS text is an attributed
escaped excerpt. The sole safe bypass is JobDescription's full-policy branch
for description_html_safe. Original/apply/company URLs are scheme/credential
validated and use safe new-tab attributes.

## 0019 — URL-driven HTMX with native fallbacks

Full documents and fragments share routes; history-restore requests always get
a full document even if HX-Request is present. Keep the search field outside
result swaps and update its preserved filter fields out of band. Desktop detail
links have ordinary full-page hrefs and separate HTMX pane URLs; mobile/no-JS
uses the full route. Country changes preserve filters and reset the cursor;
signed-in setup edits the actual profile rather than an ignored anonymous cookie.

Use one external keyboard file under 100 lines. Row forms are hidden keyboard
action targets, while pointer controls live in detail, keeping desktop rows at
a 56px minimum. Activate the real button so HTMX receives its clicked status;
missing status is rejected rather than implicitly clearing a note/state. Keep
the shortcut dialog outside the swap region so rapid triage cannot replace it.

## 0020 — Preserve token privacy without opaque browser origins

Real Chromium testing showed P2's no-referrer policy made native sign-in POSTs
send Origin: null. Use strict-origin on sign-in pages instead, superseding ADR
0014's no-referrer choice. Referrers contain origin only (never the token query),
and same-origin POST checks remain strict; null/foreign origins are still denied.
The browser regression harness exercises actual native confirmation, since
hand-built Origin headers cannot test this browser behavior.

## 0021 — Reproducible development verification and local review

Add Playwright only to development dependencies and a temporary synthetic
DB/server browser harness. It ignores real .env/mail credentials, uses no SMTP,
and covers pagination/reload, history, keyboard submission and no-JS notes/searches.
Lighthouse is a pinned temporary development CLI, not an application build
step. There is still no frontend framework, package.json, bundler or runtime CDN.
Benchmarks include complete query/facet work and in-process rendered request
roundtrips on 10k jobs; network/TLS and concurrent load are explicitly excluded.
Keep the design review checklist in docs/p3-report.md with the milestone commit
because this repository has no remote PR configured; do not publish a PR merely
to manufacture that review artifact.

## 0022 — Audience-independent assessments, approximate overlap and closed scopes

Store scope, signals and international hiring probability without identity. Compute
verdicts with Audience at read time. Exclusions override extra authorizations;
known incompatible hiring modes cap probability below the Unclear threshold.
A non-explicit probability above 90% remains Likely; Confirmed requires explicit
permission, resolving the plan's otherwise unassigned high-probability case.

Extend scope and both SQL projection tables with timezone_approximate. Unspecified
overlap or “Europe timezones” never establishes an exact numeric resident interval.
Such evidence caps a geographic yes at maybe; unknown numeric bounds remain
maybe. Conflicting mandatory country constraints are intersected; an empty result
falls back to unknown rather than inventing permission. Explicit role-level
country alternatives can supersede a narrower primary board location; bare
contradictory “US Only” fragments are treated as ambiguous. Salary and benefit
country qualifiers cannot become role residence limits. Remote flags alone do
not establish worldwide scope. Keep a small documented city alias list for ATS
locations, with ambiguous bare Georgia/Congo deliberately unresolved.

## 0023 — Human-selected inclusive default, preserved personal preferences

The human selected four hours, all hiring modes, and restricted jobs visible but
ranked low. New searches default to eligibility order; new accounts explicitly
store default_min_label=restricted, meaning all labels. Existing profile rows
retain their saved choice, and explicit URLs/saved searches control their own
filters and sort. Keep the historical database server default (likely) for schema
compatibility; application account creation and profile defaults explicitly write
the new choice. This avoids rebuilding personal tables merely to change a default.
Personal settings remain exclusively in database profiles.

## 0024 — Append-only history, idempotence and shared SQL work

Write each changed assessment, its signal ledger and current projection in one
short transaction. Keep historical signals referenced by previous assessments.
Canonical comparison skips unchanged work; configuration/reference-data digests
are part of model_version and extractor versions identify code rules. Reassess
and reparse perform no requests or liveness updates. Ingest assesses after
successful snapshot writes and preserves the existing all-success closure rule.

Materialize geographic match, probability and label as successive SQLite CTEs.
Page sorting/filtering and batched count/facet aggregates reuse the same builder.
This avoids repeatedly expanding country EXISTS predicates for every label/rank
comparison. The initial 10k personalized workload exceeded 590ms; the measured
replacement is under 100ms. Signed page cursors also bind the full Audience so a
profile change cannot silently reuse a cursor from a different ordering.

## 0025 — Independently reviewed development gold, explicit calibration limits

The initial 150 cases are recorded real ATS excerpts, reviewed independently of
extractor code by two research reviewers. Preserve quotes, labels, annotation
notes and provenance. These are agent-reviewed development labels, not human
adjudication, complete postings or held-out calibration. Rule development used
this set. Geographic and source imbalance, and correlated audience evaluations,
limit any generalization from its precision/Brier numbers. Freeze initial metrics
and enforce regression bounds plus a minimum Confirmed support in pytest/CI;
never rewrite truth from extractor output to make a metric pass. Human annotation
is available through the scope-based CLI. UI percentages disclose their initial,
unfitted nature. Outcomes and held-out calibration remain P8.

UN M49 provides geographic reference sets, EU membership comes from official EU
sources, and EMEA/APAC are documented project composites. South America is the
M49 LATAM/Caribbean set minus Central America and Caribbean, not all LATAM.
See docs/regions.md for memberships and ambiguity policy.

## 0026 — Kamal first; explicit public launch choices

The human selected Kamal, open sign-up, indexable public job pages and continued
attributed excerpts. Supply a Kamal 2.12 single-host web/ingest/backup deployment,
with native Kamal HTTPS proxy, plus Compose/Caddy as an alternative. This changes
the original proxy preference to match the user's operating workflow. No real
host, registry, domain/contact or backup destination has been supplied; the live
launch gate stays open and no deploy/push/SSH action is inferred from local checks.

Only clean anonymous job GETs are indexable. Query/country-cookie personalized,
signed-in, search and admin responses remain noindex, with canonical clean job URLs.
Public assets are crawlable for rendering. Open sign-up keeps existing verified
magic-link creation; there is no invitation/password/OAuth path in this phase.

## 0027 — DNS pinning below HTTP, fixed-host ATS imports

Use HTTPCore's documented network backend interface to connect to a validated IP
while retaining original HTTP Host and TLS SNI. Resolve once per redirect hop,
reject mixed private/public answers, special/transition/metadata ranges and
unapproved hosts, and reject HTTPS downgrades. Bound the whole operation, redirect
count, media type and streamed decoded size. Request identity encoding and reject
compressed responses before decompression. Disable environment proxies. No generic
HTML crawler is enabled; P6 must add robots-aware crawling before using HTML.

Interpret pasted ATS URLs locally, then fetch only the complete documented board
API. Normalize before writing; verify a supplied posting ID is open. Never advance
absence/closure counters from manual imports. Import attempts use an atomic
rolling-24h quota in the existing per-user audit ledger, which is exported/deleted
with the account. This survives memory-limiter resets without another personal
configuration/table. A shared-volume writer lease prevents scheduled/manual
catalog overlap. Database admin operations independently check active admin status.

## 0028 — In-memory snapshot encryption and safe recovery

Use SQLite's online backup API and AES-256-GCM with a separate environment key,
random nonce, authenticated format header and private archive permissions. Keep
snapshot plaintext in memory; normalize WAL image header bytes 18/19 following
SQLite's documented deserialize workaround. Source journal settings stay WAL.
Reject databases over 1GiB, rather than silently exhausting an unbounded buffer;
RAM requirements and larger-DB alternatives are documented. Retain encrypted
archives 30 days, secure recovery keys separately and revoke all restored session/
login-token rows. Restores require a new destination and never replace the live DB.

The synthetic full-schema drill verifies accounts, FTS, integrity, token revocation
and source preservation. It cannot certify an unspecified off-host destination or
its key recovery procedure. Public policies explicitly describe backup retention
and post-backup deletion/takedown reconciliation before reopening after recovery.

## 0029 — Public-only cache and separate HTTP concurrency budget

The first 10k-row, 50-client test returned all pages but measured p95 about 3s.
Cache anonymous search results only: 10 seconds, 128 entries/16MiB maximum, keyed
by normalized search/Audience/cursor. Every catalog mutation increments a database
revision, invalidating immediately across processes; takedowns never wait for TTL.
All authenticated results, private notes and detail reads bypass this cache.
Responses remain private/no-store and each HTML rendering has fresh CSRF context.

Keep the original <100ms standalone SQL/search budget. The load harness separately
sets a 1s p95 whole-HTTP-page budget before measuring, with one worker, 50 concurrent
clients and 20% signed-in traffic. This includes queuing/rendering, excludes WAN and
public TLS, and is reported separately rather than relabelling it as a sub-100ms
concurrent response. Cache hits reduce local p95 to under 1s. The actual deployment
host must be measured once selected; local architecture is not a capacity promise.

## 0030 — Operational privacy extends through the proxy

Structured app events include route templates, exception class, status/duration
and random request ID, excluding exception text, URLs/queries, emails and raw IPs.
Disable access/proxy logging; ordinary proxy logs otherwise expose client IPs and
magic-link query tokens. Kamal's proxy Docker logging setting is global, so the
runbook requires a dedicated proxy or review of shared-host effects before boot.
Trusted proxy settings accept exact IPs only, never CIDRs/wildcards/hostnames.
Internal Host values are accepted solely for data-free readiness probes. Production
also requires a contact address and rejects Mailtrap's sandbox SMTP and placeholder
secret prefixes. Source link-only policy also withholds ledger quotes, retaining
signal metadata/original links and an explicit explanation.
