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
