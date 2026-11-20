# Source audit — P1.0

Audited **2026-11-20**, against primary documentation and bounded public GET
requests. This is a technical/source-policy assessment, not a grant of rights.
No LinkedIn or Indeed requests, applications, account access, or messages were
made. “Tested” below means a request actually returned the stated result on the
audit date; “docs only” is deliberately weaker. Counts are observations, not
coverage promises. A browser fetch without exposed HTTP status is described as
“readable”, not HTTP 200.

## Decisions and operational policy

- Implement Greenhouse, Lever and Ashby first using their documented board APIs.
  These are per-employer feeds: an employer/board identifier must be discovered
  and verified; none supplies an exhaustive cross-employer directory.
- The human approved `remoteintech/remote-jobs` and
  `yanirs/established-remote` as factual company-discovery seeds after this audit.
  A list entry is neither evidence of a current opening nor worldwide hiring.
- The human selected **excerpt + attribution + original link** when ingestion
  is permitted but full republication rights are unclear. This is a product
  default, not a conclusion that every accessible source permits ingestion or
  excerpts. Explicit restrictions override it; uncertain access remains disabled
  or `link_only` pending review. Retain provenance and separate ingestion access,
  public display policy and policy-review date per source/company.
- No full-description public display is approved by this audit. ATS docs below
  primarily describe employers building their own careers sites, not a blanket
  third-party redistribution licence. Employer-specific terms and removal
  requests still apply. Preserve source URLs and attribution; do not imply an
  employer endorses Actually Remote.
- Suggested local limits where upstream GET quotas are unspecified: one in-flight
  request per host, at least one second between requests, daily board refresh,
  exponential backoff with jitter, and obey `Retry-After`/429. These are our
  conservative defaults, not vendor promises. Cache responses and record fetch
  failures separately from successful empty boards; only a complete successful
  board traversal may mark previously seen jobs missing.

## First ATS adapters

| Source | Exact read contract and identity | Authentication, limits and policy | Verification |
| --- | --- | --- | --- |
| Greenhouse | `GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true`; detail `/jobs/{id}`. Use job-post `id`, not `internal_job_id`; the latter may be null for prospect posts. `content=true` adds descriptions, offices and departments. Preserve `absolute_url`, location, metadata and `updated_at`. | GET reads require no credentials; only application submission needs Basic Auth. Docs warn requests may be rate limited without a numeric GET quota. Description content may contain HTML entities; normalize carefully and sanitize before storage/rendering. Third-party full republication permission not established. [Official contract](https://docs.greenhouse.io/job-board.html). | Live no-auth GET of `.../boards/gitlab/jobs?content=true`: **200, 246 jobs**. `.../boards/automattic/jobs?content=true`: **404**, not an empty active board. |
| Lever | `GET https://api.lever.co/v0/postings/{site}?mode=json`; EU `https://api.eu.lever.co/v0/postings/{site}?mode=json`; detail adds `/{posting_id}`. Preserve UUID `id`, `hostedUrl`, `applyUrl`, categories, plain/HTML description components and `workplaceType`; list uses `skip`/`limit`. | Public published jobs; no read credential in the documented contract. Docs explicitly acknowledge third-party scraping. Employer-domain CORS restriction does not prevent server-side fetching. Numeric 2/sec limit documented for **application POST**, not GET: do not apply it as an alleged read quota. Full republication licence not established. [Official repository](https://github.com/lever/postings-api). | Live `https://api.lever.co/v0/postings/leverdemo?mode=json`: **200, 10 jobs**. Demo board verifies schema, not production coverage; EU docs only. |
| Ashby | `GET https://api.ashbyhq.com/posting-api/job-board/{JOB_BOARD_NAME}?includeCompensation=true`. Preserve board case and job `id` when supplied, `jobUrl`, `applyUrl`, descriptions, primary/secondary locations, address and publication timestamp. Exclude `isListed=false`. | Documented public feed, no key in request example. `isRemote=true` includes **Hybrid**: use `workplaceType` to distinguish Remote/Hybrid/OnSite. Missing country is unknown. No numeric posting-feed quota verified; the separate authenticated API's per-key limit must not be imported here. Full republication rights unestablished. [Official posting API](https://developers.ashbyhq.com/docs/public-job-posting-api). | Live lowercase `/ashby?...`: **403**; lowercase `/deel?...`: **200, empty jobs**; exact list-supplied `/Deel?...`: **403**. Thus documented support is confirmed but a populated Ashby board was not verified by this audit. An empty response from a guessed/wrong-case board does not verify company identity. |

These probes are independent of subsequent ingestion acceptance results. Do not
claim a populated Ashby run or 50-company coverage from this audit alone.

During parallel implementation the parent agent additionally reported successful
fixture acquisition: GitLab Greenhouse **246**, Spotify Lever **94**, Linear
Ashby **32**; three job examples per source saved by that agent. These are
parent-reported live snapshots, not probes independently repeated in this audit.
Linear demonstrates populated public Ashby access despite the failed Deel
requests above. Consult the eventual ingestion run report for response status,
capture metadata and coverage acceptance rather than treating fixture examples
as the complete board.

## Additional ATS: defer adapters beyond P1

| Source | Public access status / exact endpoint | Quotas and recommendation |
| --- | --- | --- |
| Workable | Official help documents public `GET https://www.workable.com/api/accounts/{subdomain}?details=true`, plus `/locations` and `/departments`. This differs from authenticated `GET https://{subdomain}.workable.com/spi/v3/jobs` (Bearer token, `r_jobs`, published-state filter). [Career-page guide](https://help.workable.com/hc/en-us/articles/115012771647-Using-the-Workable-API-to-create-a-careers-page). Public probe for `workable` returned **404**; no valid populated public board verified. | SPI account tokens 10 requests/10 seconds; OAuth/partner 50/10 seconds. Do not assume identical public-feed quota; follow 429. Public endpoint documented, but third-party reuse rights and board identity need review. [Official limits](https://workable.readme.io/reference/rate-limits). |
| Recruitee | `GET https://{company}.recruitee.com/api/offers/`, detail `/api/offers/{id}`. **Current auth transition:** `X-Careers-Sites-Token` is required by **10 February 2027**; uncredentialed calls then return 401. XML/widget not covered by that token requirement. Docs only, no live board tested. [Authentication](https://docs.recruitee.com/reference/authentication-1), [offers](https://docs.recruitee.com/reference/offers). | Numeric rate limit not verified. Do not ship a durable unauthenticated JSON adapter based on older examples. Obtain company-authorized token or audit a documented enabled XML feed separately. |
| SmartRecruiters | `GET https://api.smartrecruiters.com/v1/companies/{companyIdentifier}/postings?limit={limit}&offset={offset}`; detail appends `/{postingId}`. Live company `smartrecruiters`, `limit=1`: **200**, no credentials; envelope `content`, `totalFound`, `offset`, `limit`. [Endpoints](https://developers.smartrecruiters.com/docs/endpoints). | Public postings work without auth in this probe. New overview docs mention API key/OAuth and `internal_postings_read`; detail reference says that scope applies to internal postings. Exclude internal data and defer until auth semantics/rights reviewed. Numeric GET quota unverified. [Overview](https://developers.smartrecruiters.com/docs/posting-api), [detail clarification](https://developers.smartrecruiters.com/reference/v1getposting). |
| Personio | Enabled public XML feed `GET https://{account}.jobs.personio.com/xml?language=en`; `.de` variant also documented. Employer must activate XML. Contains open positions and HTML description blocks. Docs only. [Current support](https://support.personio.de/hc/en-us/articles/207576365-Integrate-jobs-from-Personio-into-your-website-via-XML), [developer schema](https://developer.personio.de/docs/retrieving-open-job-positions). | No feed credential documented, numeric limit unverified. Feasible later after board and display-policy review; sanitize XML-derived HTML, disable external entities and bound payload. |
| Teamtailor | `GET https://api.teamtailor.com/v1/jobs`; region variants `api.na.teamtailor.com` and `api.au.teamtailor.com`. Requires account API key (`Authorization: Token token=...`); “Public Read” describes permission scope, not anonymous access. Docs only. [API](https://docs.teamtailor.com/), [regional/key guidance](https://support.teamtailor.com/en/articles/5963369-use-our-teamtailor-api). | Numeric limit not verified in this audit. Defer until authorized key and external display terms are available. Do not extract embedded keys from customer sites. |
| BambooHR | Documented `GET https://{companyDomain}.bamboohr.com/api/v1/applicant_tracking/jobs` requires authenticated caller with ATS settings access (`hiring:applications` OAuth scope). Docs only. [Job summaries](https://documentation.bamboohr.com/reference/get-job-summaries). | No documented anonymous job-board API verified; numeric read quota unverified. Private ATS API is unsuitable for default discovery. Undocumented career-site internal endpoints are not approved by this audit. |

## Discovery APIs — optional later phase, not hiring-scope truth

Aggregator metadata is a lead: verify the original employer board and retain
separate provenance. Do not replace source apply URLs where terms prohibit it.

| Source | Endpoint, access and current evidence | Display/operational policy |
| --- | --- | --- |
| Himalayas | `GET https://himalayas.app/jobs/api?limit=20`, cursor via `nextCursor`; max 20, offset deprecated. Search `/jobs/api/search`; status `/jobs/api/companies/{company}/jobs/{slug}` (410 closed). No key required; optional Bearer key. Live `limit=1`: **200** JSON. [API docs](https://himalayas.app/api). | Expressly permits own-site commercial job display: visible source link, **unchanged `applicationLink`** for Apply, expire listings, no downstream feeds/JobPosting syndication. API exception is explicit in current terms. Key allowance 60/min and 10,000/day; unauthenticated lower but unspecified. [Terms §30A and §113](https://himalayas.app/terms). Eligible after policy implementation, not auto-enabled by this audit. |
| Remotive | `GET https://remotive.com/api/remote-jobs`; no credential; live `?limit=1`: **200**. [First-party API repository](https://github.com/remotive-com/remote-jobs-api). | Source attribution and Remotive job link required; no forwarding to third-party boards/search services; listings delayed 24h; cannot gate job listing behind email/signup collection. Suggested max 4 fetches/day, >2/min blocked. Eligible only if anonymous listing access and source-link constraints are preserved. |
| Remote OK | `GET https://remoteok.com/api`; first array element is legal/update metadata, **not a job**. Live endpoint readable JSON in browser. [API and embedded legal notice](https://remoteok.com/api). | Notice requires named attribution and a followed link to original Remote OK URL; do not use logo without written permission. Numeric API limit unverified; cache conservatively. Do not strip or treat legal element as a job. Conditional future source; full employer-description rights not independently established. |
| Jobicy | Current documented `GET https://jobicy.com/api/jobs?count=100`; cursor `nextCursor`; `GET /api/jobs/status?ids={comma-separated-ids}`. No key for public feed; key/commercial API for direct ATS URLs. Live `count=1`: **200**. [First-party API/fair-use guide](https://jobicy.com/jobs-rss-feed). | Explicitly allows commercial products, caching and redistribution with credit and free-API Jobicy apply URLs. Current docs: max 100/page, last 7 days, 3h delay; absence from feed is not closure. At least 1s/request, automated pass at most hourly, obey Retry-After. Old `/api/v2/remote-jobs` is not the current contract audited here. |
| Working Nomads | `GET https://www.workingnomads.com/api/exposed_jobs/` readable JSON, no credential via browser; no official API contract or quota found. [Live endpoint](https://www.workingnomads.com/api/exposed_jobs/). | **Excluded:** current terms §3.1(d) prohibit using the service to build a competitive product/service. Public accessibility does not override this. Require written authorization before ingestion, including excerpts. [Terms](https://www.workingnomads.com/terms-and-conditions). |
| Arbeitnow | `GET https://www.arbeitnow.com/api/job-board-api`, pagination envelope `data`, `links`, `meta`; no API key. Live **200**. Primarily European jobs, includes onsite roles and boolean remote field. [First-party API announcement](https://www.arbeitnow.com/blog/job-board-api). | Free public API and job-display use described, but no explicit broad republication licence/numeric quota verified. Use factual discovery metadata and source links conservatively; excerpt only after access/display review. Never equate remote boolean with worldwide eligibility. |

## Hacker News and company lists

**HN:** official Firebase reads `https://hacker-news.firebaseio.com/v0/`:
`user/whoishiring.json` (live **200**, submitted IDs), `item/{id}.json`
(story/comment tree), and `jobstories.json` (HN jobs, distinct from monthly
Who Is Hiring comments). Identify the actual monthly thread by title/author/date,
then traverse `kids`; skip dead/deleted items. Official API docs state no current
rate limit; still throttle/cache. Comment `text` is HTML. API accessibility does
not grant a separate blanket redistribution licence for authors' comments; use
company/ATS links as leads, retain `https://news.ycombinator.com/item?id={id}`
attribution and avoid republishing full comments. [Official HN API](https://github.com/HackerNews/API).

**HN search:** `https://hn.algolia.com/api/v1/search?query=Ask%20HN%3A%20Who%20is%20hiring&tags=story,author_whoishiring`
and `/api/v1/search_by_date` are potential discovery helpers. First-party search
project and API documentation exist, but the documentation page required JS and
no search request/quota was independently verified here. Use Firebase as the
authoritative retrieval path. [Algolia-owned project](https://github.com/algolia/hn-search),
[API entry](https://hn.algolia.com/api).

**remoteintech:** audited commit
`155939ad935d22afa8edbaaf0770b99f9d0dbf0d`. README now points to a site;
company facts live in `src/companies/{slug}.md` frontmatter (`title`, `website`,
`careers_url`, region/policy). Download/tree inspection yielded **876** company
records. Repository README states ISC; LICENSE includes ISC plus component
MIT/SIL notices. Preserve relevant notices/attribution when reusing the directory.
No employer job-description rights follow from the repository licence.
[Repository](https://github.com/remoteintech/remote-jobs),
[audited tree](https://github.com/remoteintech/remote-jobs/tree/155939ad935d22afa8edbaaf0770b99f9d0dbf0d/src/companies),
[license](https://github.com/remoteintech/remote-jobs/blob/155939ad935d22afa8edbaaf0770b99f9d0dbf0d/LICENSE).

**established-remote:** README's current main list yielded **78** factual company
names, websites and job links. It describes globally hiring established tech
companies; this is a discovery assertion to verify, not a hiring guarantee.
No licence file at tested `/LICENSE` (404), nor an explicit reuse licence found
in README; retain only minimal factual names/URLs with provenance, avoiding
copied descriptions/commentary. [Original list](https://github.com/yanirs/established-remote).

Parent-agent curation input was written outside tracked source to
`/private/tmp/actually-remote-seed-candidates.json`: **954 rows** before cross-list
deduplication, including **27 list-supplied Greenhouse/Lever/Ashby links**, all
marked unverified and carrying source/license notes. No board slug was invented
or claimed verified. This artifact is input to seed curation, not a tracked fixture
or evidence of 50 live boards.

## HTML access and robots

Prefer documented APIs. Before any employer-site HTML discovery or job-page
fetch, retrieve that exact origin's current robots file and terms, apply the
actual crawler's matching rules (including redirects), and record outcome/date.
An allowed path is not a copyright licence; an unavailable robots check is not
permission. No arbitrary employer HTML scraping is approved by this audit.

| Origin / robots URL | Observed 2026-11-20 | Implication |
| --- | --- | --- |
| [Greenhouse boards](https://boards.greenhouse.io/robots.txt) | Live HTTP 200: `User-agent: *`, `Disallow: /embed/`. | Avoid embedded HTML path; check redirect destination/new `job-boards` origin separately. API hostname is distinct. |
| [Lever hosted boards](https://jobs.lever.co/robots.txt) | Live HTTP 200: wildcard Allow `/`; content signals `search=yes,ai-train=no,use=reference`; multiple specifically named AI/training crawlers disallow all. | Match actual user-agent; respect content-signal use constraints. This is not a grant to train on descriptions or generate unrestricted full-content mirrors. |
| [Ashby hosted boards](https://jobs.ashbyhq.com/robots.txt) | Readable: wildcard disallows `/meeting/`, `/b/`, `/api/`. | Use documented `api.ashbyhq.com/posting-api/...`, not hosted-site private `/api/`. |
| [HN](https://news.ycombinator.com/robots.txt) | Readable: wildcard crawl delay 30s; disallowed login/action/context paths. | Prefer Firebase; do not crawl action endpoints. |
| [Himalayas](https://himalayas.app/robots.txt), [Jobicy](https://jobicy.com/robots.txt), [Working Nomads](https://www.workingnomads.com/robots.txt) | Browser tool could not retrieve robots; no rules inferred. | No HTML crawl approval. Documented API terms are assessed separately; Working Nomads remains excluded by terms. |

Other employer/ATS HTML origins were **not tested**. Their HTML discovery must
remain off until individual robots/terms checks complete. Never bypass access
controls, CAPTCHA, blocked agents or rate limits by changing identity.

## Gate result

P1 can build the three documented public-read adapters and source-policy
enforcement. This audit does **not** certify seed ownership, current board slugs,
50-company/300-job ingestion, display-rights clearance for all employers, or
additional ATS/aggregator adapters. Verify those separately with a dated run
report before marking the P1 milestone complete; repeat policy checks before
public launch and when upstream documentation changes.
