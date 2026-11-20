# P5 engineering checkpoint — public readiness

The implementation is ready for deployment review. **P5's full launch gate is
still open:** the human selected Kamal, open sign-up, public job indexing and
continued excerpts, but has not supplied a server/registry, domain/contact or
backup destination. No public deployment, registry push, DNS change or real mail
was performed. See the unchecked target-specific items in [deploy.md](deploy.md).

## Implementation

- Multistage uv/Python 3.15.2 Docker image with non-root UID 10001, read-only root
  filesystem support, persistent SQLite, serialized migrations and `/healthz`.
- Kamal 2.12 web/ingest/backup roles, native HTTPS and environment/secrets templates;
  Compose/Caddy alternative. Ingest every eight hours, backup/credential purge daily,
  exclusive role/catalog leases, bounded/structured logs and documented alerts.
- AES-256-GCM encrypted online SQLite backup and safe new-file restore, 30-day
  archive pruning, wrong-key/tamper rejection, credential revocation and full-schema
  drill. No plaintext backup intermediates on disk; 1GiB/memory bounds documented.
- `/admin/health` source freshness/failures/data quality and permanent job/company
  suppression, with route and repository authorization and audit events.
- Authenticated, CSRF-protected ATS URL import; exact hosts, verified live board/job,
  sanitized normalization, no manual closure reconciliation, persistent daily quota.
- DNS-pinned safe fetch, original TLS SNI/Host, per-hop SSRF protections, bounded
  redirects/bytes/time/types, no proxy environment or compressed-response expansion.
- Privacy/Terms/Contact/estimates pages and owner review notes; source description
  and evidence display policies; canonical public jobs indexable, all personalized/
  private/search/admin variants noindex. No analytics or third-party runtime assets.

## Recorded checks

- `just check` passes lint/format, Pyright and **229 tests**, including prior account, CSRF, IDOR, sanitizer,
  golden/parity, liveness and suppression gates plus new P5 security cases.
- [Restore drill](restore-report.json): synthetic full schema, 100 jobs, live WAL
  snapshot, encrypted archives, restored FTS/profiles, source unchanged, no revived
  session or login token. Wrong keys, tampering and overwrite attempts are tested.
- [Container/HTTPS drill](container-report.json): production image on Linux aarch64,
  temporary network/volumes/internal CA, native magic-link POST, secure host cookie,
  admin/takedown/export, policy pages, CSP/assets, indexing and no token/email logs.
  Cleanup removes only the drill's named resources. No real SMTP or external host.
- Kamal/Compose templates validated with a synthetic environment in a temporary
  directory, without reading actual `.env` values or invoking deployment commands.
- [50-client load](load-report.json): 10k jobs, 150 real local HTTP requests in three
  waves, 30 signed-in requests, all 200. Local p95 559.68ms against the predeclared
  1s whole-page budget; signed-in p95 727.97ms. Public cache is warmed by three
  representative queries; private results bypass it. WAN/TLS/target-host capacity
  are excluded. P3/P4's separate <100ms single-search SQL budget remains in force.
- Cache invalidation tests exercise live closures, scope changes and company
  takedowns; existing per-user isolation tests continue to bypass public reuse.
- CI now includes all security/gold/parity tests, encrypted restore, Docker build
  and the local HTTPS container drill. A hosted run awaits a configured remote.

## Remaining launch work

Configure the actual Kamal host, registry, domain/contact, exact proxy trust,
backup destination and recovery-key custody. Verify real certificates, Mailtrap
live sender/DNS/delivery, off-host recovery, monitoring/timer failures and target
load. Review the published policy text against actual operations. These are
explicit launch checks, not completed by the synthetic local drills. Do not mark
P5 complete or begin P6 until [the launch checklist](deploy.md#launch-checklist)
is fully satisfied.
