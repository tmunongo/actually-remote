> Historical public-product specification. The local-first workflow in the README
> and docs/local-epochs.md supersedes account, SMTP and hosted-launch requirements.

# Identity and profile — P2

## Run with Mailtrap

Use Python 3.15+ and run from the project root:

```sh
uv sync
cp .env.example .env
# Edit .env with your Mailtrap Integration values.
uv run remotefit db-upgrade
uv run remotefit serve
```

Visit **http://localhost:8000/signin**. `Settings` reads `.env`; explicitly set
process environment variables take precedence. `.env` is ignored by Git and is
operational configuration only. Every person's profile remains in SQLite.
The application never needs you to paste credentials into chat.

The example targets Mailtrap **Sandbox**: `sandbox.smtp.mailtrap.io`, port 2525,
`SMTP_SECURITY=starttls`, and the inbox's username/password. Sandbox captures
messages instead of delivering to the recipient; open the sign-in link from the
captured message. For real delivery, copy the live sending integration values
and use an allowed verified sender in `MAIL_FROM`. Complete the provider’s
SPF/DKIM/DMARC domain setup before public delivery. The app supports explicit
STARTTLS or implicit TLS (`SMTP_SECURITY=ssl`, typically port 465), and never
falls back to unencrypted SMTP. Keep BASE_URL equal to the origin you browse;
it controls magic-link destinations, trusted hosts and CSRF origin checks.
Primary-source provider notes are in [frontend-dependencies.md](frontend-dependencies.md).

Without an `.env`, the default development console mailer prints the link to
stderr. That is the explicit development exception to token-free logging. Do
not use it in production; production startup rejects it and dev autologin.

## Implemented routes

| Route | Access and behavior |
| --- | --- |
| `GET /` | Job ledger with anonymous country setup (P3) |
| `GET/POST /signin` | Same response for existing/new/invalid/rate-limited addresses; email magic link |
| `GET /signin/confirm?token=...` | Read-only confirmation; scanners cannot consume the token |
| `POST /signin/confirm` | CSRF/origin check, rate limit, atomic single-use redemption, rotated session |
| `POST /logout` | Revoke this session, clear its cookie |
| `POST /sessions/revoke` | Revoke every session for the requesting user |
| `GET/POST /profile` | Read and save only the authenticated user's profile |
| `POST /profile/preview` | CSRF-protected live summary fragment; no profile write |
| `GET /profile/export` | JSON attachment of the authenticated user's stored data; no-store |
| `POST /profile/delete` | CSRF and typed DELETE confirmation; hard deletion and session revocation |
| `POST /country` | Validate ISO country; plain functional country cookie |
| `GET /admin` | Administrator dependency, no privilege-granting web route |
| `GET /healthz` | Health status |

`?country=ZW` overrides the anonymous country cookie without writing it. A
signed-in viewer uses the saved profile. The resulting `Audience` contains no
user identity; timezone offsets account for DST on the evaluation date. The
profile's live summary is an enhancement; saving works without JavaScript.
P3 replaces the P2 home shell with browsing; eligibility calculation remains P4.

## Operational commands

```sh
uv run remotefit create-admin admin@example.org
uv run remotefit purge-expired
```

Creating an administrator does not mark email ownership verified; magic-link
sign-in still proves ownership. `purge-expired` removes expired sessions and
expired/used login tokens. Run it periodically in the P5 deployment schedule.
A disabled user cannot redeem a link or use an existing session.

## Security choices

Magic links use 32 random bytes, a 15-minute expiry, SHA-256 database hashes and
single-use atomic redemption. Sessions use independently generated 32-byte IDs,
SHA-256 hashes, separate random CSRF tokens and 30-day sliding expiry. The raw
session value exists only in the browser/request, with a `__Host-` Secure,
HttpOnly, SameSite=Lax, Path=/ cookie and no Domain. Local browser checks used
localhost, where the tested Chromium accepted the Secure functional cookie.

Authenticated CSRF tokens come from the server-side session. Anonymous forms use
one-hour signed stateless CSRF tokens plus mandatory same-origin Origin/Referer
checks; they introduce no third cookie. All profile/state changes are POSTs.
Request bodies are capped at 64 KiB; form fields/files are bounded.

The in-process limiter hashes keys with HMAC and bounds its memory. Login
requests allow 3/email/hour and 10/IP/hour, confirmation allows 30/IP/minute.
Throttled email requests retain the generic response. Client addresses from
forwarded headers are used only behind explicitly trusted proxy IPs; a chain
is walked from the trusted end. **Run one web worker with this limiter**;
P5 must select a shared limiter before enabling multiple workers/hosts.

JinjaX renders through an explicitly autoescaped environment. HTMX 2.0.11 is
vendored, with evaluation, script swapping, remote requests, inline indicator
CSS and history caching disabled. CSS is external, including colocated component
assets; template sources are not served by that asset route. IBM Plex fonts and
licenses are local. There are no runtime CDN/font/analytics requests, inline
scripts, inline styles, unsafe `safe` calls or third-party description rendering
in P2. The description component and its single sanitized HTML escape bypass
belong to P3.

CSP, HSTS, nosniff, permissions/referrer policies and noindex headers cover HTML,
JSON, redirects, errors and static assets. Account pages use no-store; magic-link
pages use strict-origin (origin only, never the token query). Uvicorn request-line logs are disabled because query
strings contain tokens. Application failures emit only a categorical error type,
never exception text, parameters, email addresses or raw IPs. Reverse-proxy logs
must also omit/redact query strings when the P5 proxy is configured.

Personal repository methods require user_id and filter on it. Credential lookup
and redemption are isolated in the auth repository because identity cannot be
known before validating a credential. Deletion removes the user, dependent rows,
pending/used email tokens and user-attributed audit rows. An anonymous deletion
event remains, with no identity in metadata. Shared catalog data stays intact.

## Verification

`just check` passes lint/format, Pyright and **111 tests** on Python 3.15.2.
Tests cover scanner-safe GETs, single use/expiry, session rotation, cookie flags,
CSRF and origin rejection, every applicable per-user route's isolation, profile
validation/Audience construction, anonymous country behavior, export/deletion,
admin-only access, cleanup, dev shortcuts, production guards, throttling, proxy
trust, TLS-before-SMTP-credentials and failure-safe responses/logs.

A real local Chromium session exercised HTMX country-change summary updates,
full-page profile saving/default timezone selection, and desktop/mobile layouts.
There were no console/CSP errors or horizontal overflow at 1360px and 390px.
Screenshots were inspected in light/dark themes. A separate browser context with
JavaScript disabled successfully saved a profile and selected Europe/Berlin as
the country default. Text-token contrast against the page surface was calculated:
minimum 5.20:1 light and 7.84:1 dark. This is not a Lighthouse >=95 claim; that gate is P3.
The browser check used a separate gitignored preview DB and a synthetic local
account. No Mailtrap credentials were read, no external message was sent, and
provider delivery is not claimed as verified. SMTP interaction is mocked in
unit tests; route sign-in runs end-to-end with an injected test inbox.

P2 is complete. Public deployment remains gated on P5; digests and OAuth remain
P8. The existing upstream FastAPI/Starlette httpx deprecation warning is non-failing.
