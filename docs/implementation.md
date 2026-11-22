# Local application workspace — current roadmap

The local-first integration requested on 2026-11-22 supersedes the historical public-product roadmap below. No public launch or hosted account mode is part of this release.

| Epoch | Deliverable | Status |
| --- | --- | --- |
| 1 | Local workspace and quiet modern UI foundation | Complete: 190 tests, Ruff and Pyright |
| 2 | Career profile, achievement bank, encrypted local settings | Complete: 194 tests, Ruff and Pyright |
| 3 | Markdown editor, revisions and measured PDF export | Complete: 199 tests, Ruff and Pyright |
| 4 | Gemini tailoring, generation status and fitting proposals | Complete: 208 tests, Ruff and Pyright |
| 5 | Application workflow, responsive/browser verification and documentation | Complete: 214 tests, browser/container/restore/wheel and live synthetic API probe |

Each epoch receives checks and a checkpoint commit before the next begins. Personal input files and runtime data remain outside git.

---

# Historical public-product implementation

The human's supplied public multi-user plan is authoritative. Work proceeds in
order, with a commit after each phase passes. No scraper may fetch LinkedIn or
Indeed. Python is managed with uv; frontend uses plain CSS, JinjaX, HTMX and a
small vanilla JS file. Personal settings belong only in database profiles.

| Phase | Milestone gate | Status |
| --- | --- | --- |
| P0 | uv CLI help and `just check`; settings safety, WAL, full baseline | Complete: installed CLI and all checks pass |
| P1 | Source audit, 100+ seed companies, 300+ open jobs across 50+ companies; idempotence, failed-fetch liveness, XSS and adapter tests | Complete: 4,779 jobs / 51 companies, 64 tests; see ingestion-report.md |
| P2 | Design tokens and shell, magic links, sessions, CSRF, limits, headers, Audience, profile, export/deletion; applicable security tests | Complete: magic links/Mailtrap, 111 tests, browser-verified profile flow |
| P3 | URL-driven browse/search/triage and JinjaX; <100ms search on 10k rows; no-JS operation; accessibility >=95 | Complete: 131 tests, browser harness, p95 requests <23ms, Lighthouse 100 on all four pages |
| P4 | Scope/evidence/projections, Python/SQL parity, 150 true-scope gold jobs, Confirmed precision >=90%, reliability report | Complete: 169 tests, 97.47% development-set precision, all audiences >=90%, personalized p95 <=60.16ms |
| P5 | Public readiness: deployment, encrypted backup/restore drill, policy pages, source policy enforcement, admin, safe import, load/security checks | Engineering checkpoint; launch target/SMTP/backup/monitoring checks pending; see p5-report.md |
| P6 | Discovery and more ATS; 100+ detected companies from 50 seeds; precision report | Not started |
| P7 | Company/country priors and optional quote-verified LLM; no metric regressions | Not started |
| P8 | Consent-based outcomes, calibrated weights, digests, OAuth | Not started |

Dogfood requires P0–P4. Public launch requires P0–P5. No production deployment is
implied by a scaffold commit.

## Human decisions at phase boundaries

- P0: name is Actually Remote; production domain remains unset.
- P1: source display policies after audit; trusted seed lists/aggregators.
- P2: human chose magic links and Mailtrap through `.env`.
- P4: confirm timezone/hiring-mode/region filtering defaults.
- P5: open vs invited signup, indexing (default no), hosting and encrypted backup destination; recheck display policies.
- P6: additional trusted discovery lists/aggregators.
- P7: optional LLM endpoint, disabled by default.

## Required boundaries from P2 onward

Domain consumes Audience, never User. Routes call services/auth, never SQL.
Every personal repository requires user_id, with per-route IDOR tests. Magic
links and sessions store only random-token hashes; login requires POST after
preview. Every mutation has CSRF and origin protection. No email, raw IP or token
in logs. Cookies and strict CSP match the supplied plan, with vendored scripts
and fonts, no inline script/style. HTML is sanitized at ingest and only the
sanitized description component may render safe HTML. Unfixed URL fetches go
through one SSRF-protected fetcher with DNS-pinned connections and per-hop
validation. Import only recognized ATS hosts. Account deletion cascades and
export includes all personal data. Sharing outcomes defaults off. Suppression
survives ingestion and source display policies control rendering.

## P0 verification checkpoint

- Passed with pre-existing local Python 3.12 tooling: Ruff lint, Ruff format
  check, and all **20 pytest cases**. No other project's files were changed.
- Tests cover production startup guards, environment overrides, secret repr,
  SQLite connection pragmas, STRICT table creation, FTS5 querying, migration
  upgrade/idempotence/downgrade/re-upgrade, model/schema consistency, email
  uniqueness, foreign-key rejection, profile deletion cascade, CLI help and
  migration command, and the health endpoint.
- `python -m remotefit.cli --help` passes with that local toolchain.
- Blocked: `uv sync` cannot resolve pypi.org. A writable cache was tried, as was
  offline resolution; the writable cache has no required packages. No lockfile
  can be generated honestly. The uv-installed `remotefit --help`, Pyright and
  `uv run just check` remain unverified. No automated approval was requested.
- The scaffold checkpoint commit preserves the work; it does **not** certify
  completion of P0. After dependencies become reachable, run `uv sync`,
  `uv run remotefit --help`, and `uv run just check`, resolve any failures, then
  commit the completed P0 milestone before beginning P1's source audit.

## P0 completed verification

The dependency blocker was resolved with authorized cache/network access.
`uv sync`, `uv run remotefit --help`, and `just check` pass using the project's
locked environment: Ruff lint/format, Pyright (zero errors), and 20 pytest cases.
The system now has `just`; the uv-managed development tool remains available.
Pyright explicitly uses `.venv` to avoid selecting a host Python environment.
One upstream FastAPI/Starlette httpx deprecation warning is non-failing.
The earlier checkpoint notes are retained as history, superseded by this gate.

## P1 completed verification

P1.0 source audit committed separately as 80f54bf. Human decisions on approved
seed lists and excerpt display are recorded in docs/sources.md and the ADR log.
P1 live coverage, deduplication and failure behavior are recorded with exact run
counts in [ingestion-report.md](ingestion-report.md). `just check` passes all 64
tests, lint/format and Pyright. The phase gate is satisfied before P2 begins.

## P2 completed verification

Magic links and Mailtrap were selected by the human. The existing P0 account
schema supports P2 without a schema migration. Identity/profile security and
operational verification are recorded in [identity.md](identity.md). `just check`
passes 111 tests plus lint/format and Pyright on Python 3.15.2. The profile flow
was exercised in a real local browser at desktop/mobile sizes without CSP or
console errors. Mailtrap delivery itself awaits human credentials, with SMTP
TLS/message handling covered by mocks and local sign-in by an injected inbox.

## P3 completed verification

[P3 acceptance](p3-report.md) records search/indexing, URL state, triage and notes,
saved-search isolation, source-policy handling, the review checklist and
reproducible verification. `just check` passes 131 tests plus lint/format and
Pyright. `just browser-check` guards real-browser sign-in, keyset reload/history,
keyboard actions, mobile detail and no-JS personal flows. On a 10k-job fixture,
repository p95 is <=44.92ms and complete in-process search request p95 is <=22.82ms
for the measured text workload. Lighthouse accessibility is 100 on list/detail/
sign-in/profile. Source policies are enforced before P5 rather than exposing full
descriptions in the interim. Per-viewer inference and SQL parity remain P4.

## P4 completed verification

[P4 acceptance](p4-report.md) records the implementation, full gate, SQL/Python
parity, independent development-label provenance, reliability table, performance
and offline idempotence. Restricted jobs remain visible in the inclusive new-account
default, with saved preferences preserved. No P5 work or public launch is implied.

## P5 engineering checkpoint

[P5 report](p5-report.md) records the Kamal-first implementation and local security,
load, encrypted recovery and production HTTPS drills. The human chose open signup,
clean public-job indexing and continued excerpts. Actual host/domain/contact, image
registry, off-host backup and target-specific checks remain pending. P5 is not
marked complete and P6 has not started.
