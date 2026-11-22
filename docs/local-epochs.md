# Local workspace acceptance checkpoints

## Epoch 1

Replaced active login/email/admin routes with an implicit local workspace. The existing catalogue and ownership foreign keys remain intact. Legacy multi-account browser contracts were replaced with local persistence, CSRF/origin, host, error-redaction and progress/search regressions. Historical authentication modules and schema remain migration-compatible but are not mounted in the app.

Verification: 190 pytest cases passed; Ruff lint/format and Pyright passed. The lower test count reflects retirement of hosted identity/browser scenarios, not skipped tests. Existing ingestion, eligibility, source-policy, database and repository checks remain active.

## Epoch 2

Career facts and achievement records have stable IDs, enable/exclude controls, tags and optimistic save checks. Markdown imports stage a proposal and flag inconsistent dates. Writing preferences and an AES-GCM-encrypted Gemini key persist locally; the private machine key is created only when a credential is saved. Ordinary data export excludes credential ciphertext.

Verification: 194 tests, Ruff and Pyright passed, including import deduplication/date conflicts, staged review, stale edits, encryption/restart/removal and native settings forms. The real input files were staged for review in the ignored local database, with a pre-integration SQLite copy retained locally. No real API key was read or used.

