> Historical public-product specification. The local-first workflow in the README
> and docs/local-epochs.md supersedes account, SMTP and hosted-launch requirements.

# Privacy and public policy review notes

Draft policy text is in `services/policies.py`, rendered on `/privacy`, `/terms`,
`/contact` and `/estimates`. This is an operational description for owner review,
not a claim that every jurisdiction's legal requirements have been assessed.
Review the operator identity, jurisdiction, legal basis, rights/request process
and limitation wording with a lawyer where appropriate before public launch.
The actual contact address, hosting location and backup destination are still
unset; they must describe the eventual deployment accurately.

## Data and boundaries

- Personal: email, profile (residence, timezone, authorizations/preferences),
  session/token hashes, CSRF tokens, private job state/notes, applications,
  saved searches and scoped audit events. No passports or immigration documents.
- Public: employer catalog, raw ATS payloads, normalized/sanitized descriptions,
  scopes and quoted signal history. Source policies govern description/evidence
  rendering; unknown/link-only policies withhold quoted text.
- Functional cookies only: secure HttpOnly host session and optional country.
  No advertising, third-party analytics, hosted fonts or runtime CDNs.
- Mailtrap SMTP receives recipient addresses and sign-in links for delivery.
  Live sending is required in production; sandbox capture is rejected at startup.
- Export includes all personal tables and credential metadata; it requires the
  current account. Deletion hard-deletes the live user/dependents and revokes
  sessions, with an anonymous deletion audit event. Import-quota events use the
  existing per-user audit ledger and follow that export/deletion behavior.
- Outcome sharing stays off by default. No P8 outcome fitting or digests are
  enabled, and no LLM receives posting/profile information.

## Logs, caches and backups

Application operational JSON contains route templates, method/status, duration,
random request ID and exception class, never exception text, URLs/queries,
emails, sign-in links, cookies or raw client IPs. Access logs are disabled.
Kamal-proxy/Caddy request logging must remain disabled because their ordinary
request logs can retain IPs and magic-link query strings. The supplied Kamal
proxy setting is global: use a dedicated proxy or review effects on other apps
before applying it to an existing shared Kamal host. Docker app logs rotate by
size; do not enable framework debug logging or capture request bodies.

The anonymous-only search cache stores public catalog results for up to ten
seconds, bounded to 16MiB/128 entries. It never caches authenticated results,
private notes or job details. Database revisions invalidate it on every catalog
mutation, including closures, exclusions and takedowns. Authenticated HTML is
never reused between accounts. Responses retain private/no-store headers.

Backups use SQLite's online backup API and AES-256-GCM authenticated encryption
with an independent environment key. No plaintext backup snapshot is written to
disk; the operator-controlled restore destination is plaintext live SQLite.
Snapshot/encryption memory use is several times DB size, with a 1GiB source cap.
For larger files use streaming tooling, rather than raising the cap blindly.
Only encrypted `.arb` files older than 30 days are pruned. Key recovery copies
must be stored separately from the deployment host. Encrypted storage is not
by itself off-site redundancy: an off-host destination/mirror remains a launch
configuration choice.

Deleting an account removes live data immediately; an older encrypted backup can
contain it until retention expires. A disaster restore revokes all old sessions
and login links. Keep the restored service private while checking deletion and
takedown requests received after the backup and reconciling them before reopening.
Do not promise zero retention in backups or blindly reopen an old catalog.

## Public indexing

The human chose indexing for clean, anonymous `/jobs/ID` pages. Query-bearing,
country-cookie personalized, signed-in, search, profile and admin responses stay
noindex. Job variants carry a canonical clean job URL. Only minimal public
catalog content is indexable; notes/profiles and user states never become public.

## Owner review before launch

- Confirm a monitored contact/takedown mailbox, operator details and actual
  hosting/SMTP/backup arrangements.
- Confirm the published policy text and 30-day encrypted-backup retention match
  operations; implement a deletion/takedown reconciliation process for recovery.
- Review source terms and retain excerpt attribution/original links. Suppression
  removes public visibility and persists through later verified imports/ingest;
  archival raw/catalog evidence is not automatically destroyed by a takedown.
- Confirm the estimate caveats and the limits of the agent-reviewed development
  reference set are visible. Percentages are not validated country-specific odds.
