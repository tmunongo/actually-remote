# Local workspace acceptance checkpoints

## Epoch 1

Replaced active login/email/admin routes with an implicit local workspace. The existing catalogue and ownership foreign keys remain intact. Legacy multi-account browser contracts were replaced with local persistence, CSRF/origin, host, error-redaction and progress/search regressions. Historical authentication modules and schema remain migration-compatible but are not mounted in the app.

Verification: 190 pytest cases passed; Ruff lint/format and Pyright passed. The lower test count reflects retirement of hosted identity/browser scenarios, not skipped tests. Existing ingestion, eligibility, source-policy, database and repository checks remain active.

## Epoch 2

Career facts and achievement records have stable IDs, enable/exclude controls, tags and optimistic save checks. Markdown imports stage a proposal and flag inconsistent dates. Writing preferences and an AES-GCM-encrypted Gemini key persist locally; the private machine key is created only when a credential is saved. Ordinary data export excludes credential ciphertext.

Verification: 194 tests, Ruff and Pyright passed, including import deduplication/date conflicts, staged review, stale edits, encryption/restart/removal and native settings forms. The real input files were staged for review in the ignored local database, with a pre-integration SQLite copy retained locally. No real API key was read or used.

## Epoch 3

Added application/job snapshots, immutable numbered document revisions, compare-and-swap saves, a Markdown editor with serialized autosave, PDF preview, explicit multi-page export and ZIP downloads. History exports use the selected revision. Rendering runs in bounded child processes with a timeout, bundled fonts and a resource allowlist; unsafe Markdown cannot load arbitrary files or URLs. The MIT notice ships with the adapted stylesheet.

Verification: 199 tests, Ruff and Pyright passed. Independent pypdf checks confirm page counts, A4/Letter dimensions, Unicode text, hyperlink annotations, overflow, revision consistency and ZIP contents. The macOS worker supplies the Homebrew dynamic-library path. Dependency locking selected Google SDK 3.6.1, WeasyPrint 70 and compatible Tenacity 9.1.4; existing ingestion checks still pass.

## Epoch 4

Job-page generation uses the full stored description; pasted descriptions work independently. Gemini receives enabled source achievements, writing guidance and a structured output schema with interaction storage disabled. Names, employment headings, dates and education are assembled locally. Invalid/disabled IDs and unsupported bullet metrics are rejected. Initial generation has at most two additional fitting calls. Later generation and fitting create separate candidates; writes made during generation survive. A unique active-run index prevents duplicate concurrent generation for an application. Shutdown/restart marks unfinished work interrupted without retrying paid calls.

Verification: 208 tests, Ruff and Pyright passed. Synthetic writer tests cover selection, provenance, edits during generation, fitting review, malformed output, missing keys, quota redaction, interruption, stateless SDK parameters and the job-page trigger using the full description. No live Gemini call has been made: a key has not been configured in the new local workspace.

## Epoch 5

Completed application progress and employer links, document-status labels, base-résumé selection independent of the larger bank, editable import categories, wrapped-bullet preservation and stale-import protection. Generation/fitting comparisons include both documents. Explicit multi-page export is labelled in the editor and ZIP controls. Updated local installation, Docker Compose and CI; historical hosted specifications are marked superseded.

Visual/browser review caught and fixed CSS layer ordering affecting mobile control contrast and updated the inline PDF viewer to fit the page width. A PDF font-resource check caught the WeasyPrint 70 URL-fetch response change; the renderer now uses a restricted URLFetcher, a shared FontConfiguration and the actual bundled font, rather than system fallback fonts.

Final verification on 2026-11-22:

- Ruff lint/format and Pyright passed; all **214 pytest cases** passed.
- Offline Chrome acceptance passed: import review, settings, full job generation with a fake writer, autosave, exported human edits, candidate review, ZIP contents, explicit applied state, mobile layout/contrast and no-JavaScript editing/notes. No console errors.
- Final local container built and passed migration/form/PDF checks as a non-root process with a read-only filesystem and loopback-only published port. Its PDF embeds the bundled font.
- Encrypted full-schema restore passed for catalogue, career data, document revisions and credential decryption using the separately retained machine key.
- The wheel built offline and includes the MIT notice, adapted stylesheet and bundled font.
- A live Gemini structured-output probe passed using the key configured in the local workspace. It used synthetic text only, with interaction storage disabled; no personal career data was sent.

The original input files remain untouched. The reviewed-import proposal contains 13 blocks and 67 achievements; base selection retains 11 source achievements, and its A4 preview fits one page with the bundled font. Existing saved career/profile/key settings were preserved. A pre-integration database copy remains in the ignored data directory. The private credential key and all personal source/output data remain outside git.

## Gemini failure diagnostics

Investigated Hydrogen generation failures on 2026-11-22. Synthetic live requests reproduced Google's HTTP 503 high-demand responses for both Hydrogen and Gemini 3.8 Flash, plus a 60-second client timeout on a full structured document request. The app previously collapsed these into the same generic failure message, obscuring the provider cause.

Failure messages now identify the selected model, HTTP status or timeout and an appropriate next action. Source validation, document format, incomplete/empty responses, PDF rendering and local save failures are distinguished. Safe diagnostic logs record only the exception type, stage and provider status. Provider bodies, keys and career text are not echoed. Failed runs offer a manual retry using current settings; the delegated browser save guard also protects forms inserted by status polling. Automatic request retries remain disabled, and saved revisions survive failures.

Verification: real-SDK mocked-transport regressions failed before the fix and passed afterward, covering 503, timeout, rejected request settings and incomplete/empty responses. All **227 pytest cases**, Ruff lint/format and Pyright passed. The isolated Chrome workflow passed, including a simulated overload followed by a successful manual retry and candidate review, with no console errors. Live diagnostic calls used only synthetic career/job text. Google's intermittent model availability is external to the app; these checks do not establish that the provider outage has ended.

## Application status and toolbar spacing

The editor previously displayed the latest three generation runs, leaving obsolete failure banners beside a new running or successful attempt. It now displays only the newest attempt on both full-page loads and status polling; prior run records remain stored. The Résumé and Cover letter buttons now use a wrapping flex group with a 12px gap.

Verification: five regressions reproduced stale failures before the fix and passed afterward for queued, running, ready, failed and interrupted attempts. All **232 pytest cases**, Ruff and Pyright passed. The Chrome workflow verified stale-error removal after a retry, visible button spacing at desktop/mobile widths, no horizontal overflow and no console errors. Screenshots were reviewed using synthetic data only.
