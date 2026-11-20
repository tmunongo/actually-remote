# P3 browse/search acceptance — 2026-11-20

## Result

The home route is now the job ledger: URL-driven search, disjunctive facet counts,
25-row keyset pages, desktop detail pane, dedicated mobile/no-JS detail pages,
saved/applied/hidden state, private notes and saved searches. Only live,
unsuppressed jobs at unsuppressed companies are returned. Hidden is a personal
list preference, not a restriction on reading an otherwise public job.

The eligibility column deliberately shows **scope only**. No personalized label,
probability or default-min-label filter is invented before P4. Initial unknown
scope displays “Unspecified” with an explanation in detail. Title-derived role
and seniority hints support navigation; they are not eligibility evidence.

## Run

```sh
uv sync
uv run remotefit db-upgrade
uv run remotefit reindex
uv run remotefit serve
```

Open `http://localhost:8000/`. Migration 0004 backfills FTS and installs triggers;
`reindex` also fills missing navigation hints in existing rows. New ingestion
maintains both automatically. Reindex does not fetch data or change liveness.
Existing Mailtrap `.env` settings continue to work and are not modified by P3.

## Search and URL contract

| Parameter | Meaning |
| --- | --- |
| `q` | Literal Unicode words, AND-combined; matches title/company/description/tags |
| `role`, `seniority` | Repeatable selections, OR within each group |
| `scope` | worldwide / countries / regions / timezone / unknown; scope only |
| `workplace` | remote by default; any / hybrid / onsite / unknown also available |
| `source` | Original ATS source |
| `salary`, `currency`, `min_salary` | Salary present, currency, annual minimum |
| `days` | Posted or first seen within 1/7/30/90 days; 0 means any time |
| `status` | Signed-in user's saved / applied / hidden; default excludes hidden |
| `sort` | newest / relevance / salary |
| `cursor` | Signed keyset cursor bound to the normalized query and viewer |
| `selected` | Selected public job in the desktop pane |
| `country` | Anonymous audience override, preserved in navigation |

A fresh entry applies the profile's optional keyword/role/seniority/salary
pre-filters, then redirects to an explicit URL. Subsequent URL values are the
state. New filters/search reset the cursor; invalid/cross-query cursors are
rejected and cannot be used to mutate job state. Salary sorting/minimum requires
one currency and a known annual period; ranges must reach the requested minimum.
No exchange-rate conversion or hourly/annual mixing is implied.

FTS weights are title 10, company 5, tags 2, description 1. User text never becomes
raw FTS operators or SQL. Exact old indexed values are supplied to contentless
FTS delete/update commands, including company renames and ownership changes.
Results, totals and facets are fetched in a bounded number of queries; a test
proves list query count stays the same for one vs many matching rows (<=12).

One GET route returns full documents or fragments by HX-Request/HX-Target.
History-restore requests always get full documents, including when HX-Request
is also set. Detail links have a normal full-page href and a desktop HTMX URL;
mobile and no-JS navigation use the normal route. Active chips, sorts, page,
selected job and country round-trip through the URL. Country changes preserve
search filters and reset pagination. Signed-in country setup links to the
profile instead of setting an anonymous cookie that would have no effect.

## Personal actions and content safety

Every state/search repository method requires user_id. There are no user IDs in
the browser-controlled authorization path. All changes require session CSRF and
same-origin checks. Notes and saved-search names are escaped. Applied state
records an application once; repeating the action does not duplicate it. Clearing
state/note leaves application history intact. New routes have authentication,
IDOR and CSRF coverage, including foreign saved-search open/delete attempts.

The job description component honors the audited full/excerpt/link_only policy
now, ahead of P5. Default ATS descriptions are attributed plain-text excerpts
with original links. Unknown policies fail closed to link-only. Only the single
`JobDescription` full-policy branch uses `| safe`, and only for the sanitized
stored field. Raw payloads never render. Apply/original/company links accept only
HTTP(S), omit embedded credentials and use noopener/noreferrer/new-tab behavior.

## Performance evidence

Reproduce with `just benchmark`. The fixture has **10,000 jobs**, 100 companies,
three ATS sources and approximately 1 KB of description text per job. The
benchmark uses a temporary database, never the live catalog or personal data.
Each workload records its first sample plus 20 warm samples. Full metrics,
Python/SQLite versions and architecture are in [search-benchmark.json](search-benchmark.json).

| Repository workload (page + totals + five facet groups) | Median | Warm p95 |
| --- | ---: | ---: |
| Remote/newest | 24.22 ms | 26.95 ms |
| Text relevance | 14.70 ms | 16.27 ms |
| Combined filters | 19.17 ms | 19.77 ms |
| Annual salary | 29.78 ms | 31.88 ms |
| Scope plus text | 36.52 ms | 44.92 ms |

In-process ASGI request/response measurements include middleware, authentication,
SQL, facets, view models and HTML rendering: **19.65 ms p95 anonymous** and
**22.82 ms p95 signed-in** for text search. They exclude network/TLS latency and
are local-machine results, not a production load claim. All measured workloads
are below the 100 ms gate. P5 still owns concurrent-user load testing.

## Browser and accessibility evidence

`just check` passes lint, formatting, Pyright and **131 pytest cases** on Python
3.15.2. `just browser-check` is an independent repeatable regression harness: a
temporary DB/server, synthetic account, local-only traffic and no real `.env` or
SMTP credentials. It checks native sign-in confirmation, pagination and reload,
Back restoration, search/filter preservation, keyboard triage/help, mobile detail
navigation, and authenticated notes/saved searches with JavaScript disabled.

The development-only Playwright runner uses `CHROME_PATH`, an installed Chrome,
or Playwright Chromium (`uv run playwright install chromium`). It is not an
application build step. There is no JavaScript framework, package.json, bundler
or runtime third-party asset request.

Lighthouse **13.6.0** measured **100 accessibility on each of list, populated
detail, sign-in and authenticated profile** in an isolated Chrome profile.
See [accessibility-report.json](accessibility-report.json) for final URLs, audit
timestamps, browser version and failed-audit lists. Profile identity was checked
as an actual authenticated profile, not a sign-in redirect. Reports contain only
summary metadata; full local DOM reports are not committed. Automated scores
are complemented by manual keyboard, mobile, no-overflow and no-JS checks; they
are not a blanket accessibility certification.

Screenshots of the real catalog UI were inspected at 1500px and 390px. Rows use
a 56px minimum on desktop and expand for wrapping/touch navigation. The mobile
filter and saved-search disclosures keep controls available without dominating
the list. Keyboard behavior lives in one **68-line** external file. Mouse controls
are in detail; hidden authenticated row forms provide the same protected action
path for keyboard shortcuts.

## Browser-only corrections found during acceptance

Chromium sent `Origin: null` for native sign-in POSTs under P2's no-referrer
policy. Sign-in now uses **strict-origin**: token query strings still never enter
referrers, and the browser sends a usable same-origin header. Null/foreign origins
remain rejected. The real-browser sign-in check guards this behavior.

Keyboard actions activate the actual button so HTMX includes its status value;
a state POST missing that value is rejected rather than interpreted as clearing
state. The shortcut dialog sits outside the results swap region so a pending
triage refresh cannot replace/close it. These behaviors are browser regressions,
not merely tests of equivalent hand-built HTTP requests.

## Design review checklist (ready to copy into a PR)

No remote is configured for this local repository. This tracked checklist and
milestone commit provide the requested review artifact; no PR is published.

- [x] Dense ruled ledger, warm paper/petrol palette, serif job titles and humanist UI.
- [x] No bento grids, rounded card tiles, purple/violet/indigo hues, glass/blur,
  decorative gradients, shadows, emoji icons or stock-illustration empty states.
- [x] No hover transforms/lift/bounce/slide; focus is visible; reduced motion honored.
- [x] No all-monospace or stark black/white treatment; mobile remains one column.
- [x] No inline script/style, unsafe evaluation, remote runtime fonts/scripts or
  arbitrary description HTML. Source policy and original links are visible.
- [x] Text plus glyph/text status; color is never the only cue. No fabricated
  eligibility probability or “Confirmed” verdict before P4.
- [x] Native forms work without JavaScript; touch controls/rail links are >=44px.
- [x] Search, filters, selection and pagination survive reload and browser history.
- [x] Per-user state/search authorization, CSRF, escaped notes and deletion/export
  regressions pass alongside existing account-security tests.
- [x] Search <100ms on the documented 10k fixture; no N+1 list queries.
- [x] Lighthouse >=95 on all four required route classes (measured 100 each).

P3 is complete. P4 remains the next gated phase; public deployment remains P5.
