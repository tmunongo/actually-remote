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

