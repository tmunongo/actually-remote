# Local workspace acceptance checkpoints

## Epoch 1

Replaced active login/email/admin routes with an implicit local workspace. The existing catalogue and ownership foreign keys remain intact. Legacy multi-account browser contracts were replaced with local persistence, CSRF/origin, host, error-redaction and progress/search regressions. Historical authentication modules and schema remain migration-compatible but are not mounted in the app.

Verification: 190 pytest cases passed; Ruff lint/format and Pyright passed. The lower test count reflects retirement of hosted identity/browser scenarios, not skipped tests. Existing ingestion, eligibility, source-policy, database and repository checks remain active.

