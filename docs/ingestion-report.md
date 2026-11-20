# P1 ingestion acceptance — 2026-11-20

## Live measurements

Local SQLite database, Python 3.12, documented public APIs only. No employer
HTML, LinkedIn or Indeed was fetched. Secrets/accounts were not involved. The
SQLite database and compressed raw records are local, gitignored artifacts.

| Run | UTC interval | Complete boards | New jobs | Seen jobs | Closed | Result |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | 11:45:55–11:46:57 | 56 | 4,779 | 4,779 | 0 | 40 candidate endpoints failed; no closure reconciliation |
| 2 | 11:48:52–11:49:37 | 56 | 0 | 4,779 | 0 | Same 40 candidates failed; retry cooldowns recorded |
| 3 | 11:50:23–11:50:38 | 56 | 0 | 4,778 | 0 | Success; unavailable boards skipped during their cooldown |

214 companies were seeded; 96 board candidates were attempted. **51 distinct
companies have ingested jobs**, satisfying the 50-company threshold. Five other
successful boards returned no public jobs; they are not counted as populated
companies. Forty candidates failed HTTP access; they are not counted as valid
boards or silently treated as empty snapshots. Denied/missing feeds are cached
for 24 hours without closing any associated jobs.

At run 3 completion, the database contains **4,779 open rows**, and **4,778 were
present in the latest successful fetch**. One posting disappeared between runs;
it remains in the deliberate two-successful-absence grace period, not newly
verified. The UI must distinguish last verification from inferred liveness.

| ATS | Stored jobs | Companies with jobs |
| --- | ---: | ---: |
| Greenhouse | 4,216 | 30 |
| Lever | 151 | 9 |
| Ashby | 412 | 12 |

SQL grouping by `(source, external_id)` found **zero duplicate groups**. Runs 2
and 3 inserted **zero additional jobs**. These counts include onsite/hybrid and
unknown roles: P1 captures the employer catalog, while search and eligibility
filters arrive in P3/P4. A remote-friendly seed is not a worldwide hiring claim.

## Reproducible local commands

```sh
uv sync
uv run remotefit db-upgrade
uv run remotefit ingest
uv run remotefit ingest --source greenhouse
uv run remotefit reparse --source greenhouse
just check
```

`ingest` exits nonzero when a requested board fails, while retaining successful
snapshots and the structured `fetch_runs` report. It never pretends the whole run
succeeded. Retry cooldowns prevent immediately retrying known unavailable
endpoints. A nonzero first run with stale seed candidates is therefore expected;
see `fetch_runs.stats_json`, board IDs and source metadata for investigation.
Set BASE_URL to the real contact origin before running a publicly deployed
crawler; the local audit explicitly used the development localhost contact.

## Automated acceptance

`just check` passes Ruff lint, Ruff format, Pyright with zero errors, and **64
tests**. Recorded fixtures contain three real job records per ATS with endpoint,
response date and sampling metadata. All tests are local; outbound adapter calls
in pipeline tests are intercepted with respx.

Tested behaviors include:

- Pure parsing and normalization for all three saved API payloads; structured
  salary, complete Lever description sections, UTC timestamps, Ashby unlisted
  exclusion and Hybrid handling; malformed/duplicate IDs fail the entire snapshot.
- XSS corpus sanitization through nh3, entity-encoded markup, unsafe URLs,
  inline-event/style removal and forced safe link attributes. No raw HTML is
  rendered in P1 (public pages are still the P0 health endpoint).
- Idempotent upsert and reparse, last-three raw retention, compressed pre-parse
  board-response storage, and source/board ownership for reconciliation.
- Two successful absences close jobs; reappearance reopens them. Failed requests,
  partial/malformed snapshots, a disconnected HTTP transport, and a cancelled
  mid-run task do not close jobs or advance absence counters. These interruptions
  are simulated at the transport/task level; the host network was not disabled.
- Failure of one requested board prevents closure on other successful boards in
  that run. Suppressed companies are not fetched; suppressed jobs stay suppressed.
- ETag/304 verification, rejected redirects, bounded responses, two concurrent
  requests maximum per host, long Retry-After deferral, and negative caching.
- Reparse uses stored raw jobs even when the source is in a network cooldown;
  it preserves all liveness timestamps and performs no requests.
- All P0 migration/integrity/settings tests continue to pass across the new schema.

## Limits and next gate

This completes P1, not public readiness. No identity, browse UI or viewer-specific
eligibility is implemented yet. Full-description republication is not enabled;
policy enforcement in public components belongs to P5. ATS discovery and
replacement of stale candidates remain P6. Company/board ownership and terms
need another review before public launch. Refresh scheduling, public contact,
backup and deployment are P5 operational work. The only current test warning is
an upstream FastAPI/Starlette httpx deprecation notice.
