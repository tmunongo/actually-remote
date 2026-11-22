> Historical hosted-deployment notes. The current release is a local workspace;
> use the README or the loopback-only Docker Compose configuration. These old
> launch gates and account/SMTP requirements do not govern the current work.

# Deployment and recovery

Kamal 2 is the primary deployment path, as selected by the human. Compose/Caddy
is also supplied for a standalone single-server installation. Neither command
has been executed against a real host. The server/registry, domain/contact and
backup destination are still human decisions; the live checklist below remains
open until they are configured and checked.

## Runtime

The multistage Dockerfile builds the frozen uv environment on Python 3.15.2;
compilers stay in the builder. The runtime defaults to production, rejects missing production settings, and uses UID/GID 10001, a read-only image
and persistent `/data`. Application code, local assets, source policies, signal
weights and region data ship in the image; `.env`, databases, keys and `.git`
never enter the build context. There is no Node/frontend build.

Use one web worker, one ingest timer and one backup timer on the **same host and
local filesystem**. SQLite is WAL with foreign keys, NORMAL synchronous mode and
a 5-second busy timeout. Avoid NFS/network filesystems for the active database.
A shared schema lock serializes startup migration. Catalog writers share a lease
so import requests cannot overlap the scheduled bulk writer. Personal writes
remain short SQLite transactions. Role timer locks prevent duplicate timers
during rolling deploy overlap. Ingest runs every eight hours; backup plus expired
credential purge runs daily. Failure leaves structured operational events; check
`/admin/health` for stale boards and failed fetch runs.

## Kamal setup

`config/deploy.yml` is validated against Kamal 2.12.0. It uses Kamal's native HTTPS
proxy, replacing the original plan's Caddy/Traefik production proxy preference.
References: [configuration](https://kamal-deploy.org/docs/configuration/overview/),
[roles](https://kamal-deploy.org/docs/configuration/roles/),
[proxy](https://kamal-deploy.org/docs/configuration/proxy/),
[environment/secrets](https://kamal-deploy.org/docs/configuration/environment-variables/).

Fill operational values in your existing ignored `.env` (or export them from a
secret manager). `scripts/kamal.py` parses `.env` without shell evaluation and
preserves explicit process-environment overrides. It invokes only the Kamal
command you supply; it does not deploy automatically.

| Variable | Required value |
| --- | --- |
| `DEPLOY_HOST`, `DEPLOY_SSH_USER` | One server IP and SSH user; firewall permits SSH and public 80/443 only |
| `DEPLOY_IMAGE`, `DEPLOY_REGISTRY`, `DEPLOY_REGISTRY_USERNAME` | Your image repository and registry login; registry defaults to ghcr.io |
| `KAMAL_REGISTRY_PASSWORD` | Registry secret from the environment |
| `DEPLOY_ARCH` | Actual server architecture, default amd64; local container drill used aarch64 |
| `PUBLIC_DOMAIN`, `CONTACT_EMAIL` | Your domain pointing to that host and a monitored public mailbox |
| `SECRET_KEY` | Independent random production secret, at least 32 characters |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `MAIL_FROM`, `SMTP_USERNAME`, `SMTP_PASSWORD` | Mailtrap live-sending integration and verified sender; no sandbox |
| `TRUSTED_PROXY_IPS` | JSON array of the proxy's exact IP(s), no wildcard, hostname or CIDR |
| `DATA_HOST_PATH` | Persistent local host directory, default `/srv/actually-remote/data` |
| `BACKUP_HOST_PATH`, `BACKUP_KEY` | Backup directory/mount and independent 32-byte URL-safe base64 encryption key |

Copy `.kamal/secrets.example` to ignored `.kamal/secrets`; it references environment
variables and contains no credential values. Do not paste real secrets into tracked
files. Provision the data and backup directories with owner `10001:10001` before
booting containers, and keep a recovery copy of BACKUP_KEY off the server.
Only the backup role receives BACKUP_KEY. Source data is on one persistent mount.

Review the resolved Kamal configuration locally; avoid sharing its output because
Kamal versions/commands can expose resolved secrets. `just deploy-check` validates
templates in a temporary directory with synthetic values and no SSH/registry calls.

Before the first application boot, boot/inspect the dedicated Kamal proxy and
set TRUSTED_PROXY_IPS to its actual address on the `kamal` network. Recheck it after
proxy replacement/network recreation. The app port is not published publicly.
Uvicorn and the application trust forwarded headers only from those addresses.
Health probes may use an internal Host header; other routes enforce the configured
public host. The proxy checks `/healthz`, which verifies connectivity and schema.

The supplied proxy has no persisted request logs (`log-driver: none` and no
log-size option). This protects client IPs and magic-link query tokens. **This is a
global Kamal proxy setting**: review existing shared apps or use a dedicated host/
proxy before changing it. Application JSON events remain available through app
logs. Do not turn on verbose HTTP/request-body logging.

When the concrete configuration and launch checklist have been reviewed:

```sh
uv run python scripts/kamal.py setup
# Later releases:
uv run python scripts/kamal.py deploy
```

These are documented operator actions, not actions run during implementation.
Kamal builds/pushes the image and starts web/ingest/backup roles together. Set up
SPF/DKIM/DMARC using Mailtrap's instructions for your actual sending domain and
verify one real sign-in delivery before opening the service. Open sign-up is the
chosen policy; only verified magic-link redemption creates an account. Create an
admin only through `remotefit create-admin EMAIL` in the deployed web container.

## Compose alternative

`docker-compose.yml` provides web, ingest, backup and Caddy HTTPS with one shared
SQLite volume. Set `.env` including BASE_URL, PUBLIC_DOMAIN, live SMTP, contact and
backup values. Pre-create BACKUP_HOST_PATH with UID/GID 10001 access. The web service
trusts only Caddy's fixed `172.30.65.2`; choose a non-conflicting subnet if needed and
update both together. Only the proxy publishes 80/443. Backups are encrypted before
being written to the mounted destination. Proxy logs are discarded.

```sh
docker compose config --quiet
docker compose up --build -d
```

The isolated container drill uses the same production image with temporary
network/volumes and an internal local CA. It contacts no real SMTP service, DNS
zone, SSH host or backup bucket. It is not a public certificate/deployment check.

## Backups and restore

The backup timer calls `remotefit backup` nightly and prunes matching encrypted
archives older than 30 days, then purges expired credentials. Alert on timer
exit, backup age >26h, unsuccessful fetch runs or stale boards >24h. JSON error
events include exception class/request ID, with no sensitive exception text.
Connect those events to your host's monitoring/alert system before launch.

`backup` uses SQLite's online backup API to include committed WAL pages. It
serializes a consistent image in memory, normalizes the WAL header according to
[SQLite's documented deserialize workaround](https://sqlite.org/c3ref/deserialize.html),
then writes AES-256-GCM encrypted data with mode 0600. Plaintext backup intermediates
are never written to disk. The current bounded implementation caps the source at
1GiB and needs several times DB size in RAM; use streaming backup tooling as the
catalog grows. A separately stored key and off-host encrypted archive are required
for recovery from host loss. A local directory alone is not off-site redundancy.

To recover, stop web and ingest first and retain the current volume for diagnosis.
Mount/copy a known archive and provide BACKUP_KEY from your recovery store:

```sh
remotefit restore /backups/actually-remote-TIMESTAMP.arb /data/recovered.db
```

The destination must not exist. Wrong keys, modified archives and invalid images
fail closed; restore never overwrites the live file. All restored sessions and
login tokens are deleted. Run `PRAGMA integrity_check` and `PRAGMA foreign_key_check`,
check job/profile counts and FTS search, and reconcile deletions/takedowns since
the archive before reopening. Point DATABASE_URL to the recovered file, run schema
upgrade/readiness, verify a fresh sign-in and take a fresh encrypted backup. Keep
old keys for archives you still retain. Never put keys in CLI arguments or logs.

`just restore-drill` rehearses full-schema restoration using synthetic accounts,
FTS and 100 jobs, checking source preservation and credential revocation.
[Recorded local drill](restore-report.json) passed. The actual destination and
recovery-key access must still be tested once chosen.

## Release, rollback and limits

Run `just check`, `just browser-check`, `just deploy-check`, `just restore-drill`,
`just container-check` and `just load-check` before release. CI runs security/gold/
parity checks, the restore drill, image build and local HTTPS container smoke.
No hosted CI run is claimed until this repo has a remote and the workflow executes.
The load test uses 10k jobs and 50 concurrent requests, 20% signed-in, in three waves.
It budgets p95 whole HTTP pages at 1s on the test host, separately from the P3/P4
<100ms single-search SQL budget. Both omit WAN/public TLS cost. Re-run on the
chosen host; local CPU/architecture measurements cannot certify that host.

Retain the last known-good image and an encrypted pre-migration backup. Rehearse
rollback against a restored copy before shipping schema changes. Older images
must understand the current Alembic revision/schema to boot; do not automatically
downgrade or overwrite the live database. P5's migration is additive and tested
up/down/re-up, but restoring a pre-release backup can lose newer personal writes.

Revisit Postgres if real traffic shows repeated database locks, multiple web hosts
are needed, or SQLite grows beyond a few GB. Do not add a second SQLite web host
pointing at a different local file. Check memory before expanding the public cache
or backup cap; private results and job details deliberately bypass that cache.

## Launch checklist

Implementation checks:

- [x] Frozen Python 3.15 runtime, non-root/read-only image, no secrets in build.
- [x] Kamal and Compose templates validate with synthetic settings.
- [x] Local production HTTPS, secure magic-link session, CSP and host protections.
- [x] Profile/export/deletion and authorization/CSRF tests, including new admin routes.
- [x] ATS-only imports, pinned DNS/TLS, redirect/size/type safeguards and persistent quotas.
- [x] Suppression survives ingest/import and invalidates anonymous search caches immediately.
- [x] Source excerpt/link-only policies enforced for descriptions and evidence.
- [x] Public policy pages, no analytics, personal/admin/search noindex; clean jobs indexable.
- [x] Online encrypted backup/full-schema restore drill and credential revocation.
- [x] 50-client local load test passes the documented whole-page budget; SQL budget retained.
- [x] Structured error/request events omit sensitive data; proxy/access logs disabled.
- [x] Security/gold/parity/restore/container checks configured in CI.

Deployment-specific checks — **pending, not automatically waived**:

- [ ] Real host/SSH/registry, architecture, persistent directories and firewall configured.
- [ ] Actual domain/DNS/HTTPS and proxy IP trust verified on that host.
- [ ] Contact mailbox/operator policy text reviewed; privacy/terms reviewed where appropriate.
- [ ] Mailtrap live sending and sender DNS verified; real sign-in delivery succeeds.
- [ ] Encrypted off-host backup destination chosen, recovery key secured separately, restore tested there.
- [ ] Freshness/error/backup-age alerts connected and timer restart/failure behavior checked.
- [ ] Load/security checks rerun on the deployment target; hosted CI workflow passes.

P5's full acceptance gate remains open while these deployment-specific items are
pending. Do not treat the engineering checkpoint as a public launch or begin P6.
