# P4 acceptance — eligibility v1

Actually Remote now stores viewer-independent scope, evidence and international
hiring probability, and derives labels from each visitor's Audience. Anonymous
visitors with no country see scope only. Country, extra authorizations, timezone
tolerance, exclusions and hiring modes affect signed-in verdicts. Explicit URLs
control filters and ordering; new searches rank by eligibility and new accounts
include restricted jobs. Existing profile preferences are preserved.

## Delivered

- Gazetteer backed by pycountry, official geographic memberships and documented
  EMEA/APAC composites in [regions.md](regions.md); exact numeric timezone ranges
  preserve fractional offsets. Unspecified overlap remains approximate.
- Posting location/text and structured ATS country/secondary-location rules,
  negation/context guards, exclusions, capped per-kind log-odds weights in
  `config/signals.yaml`. Remote flags alone never imply worldwide hiring.
- Append-only signal/assessment history with atomic current projections; no
  viewer identity enters the domain. Ingest and stored-raw reparse invoke the
  same assessor. Suppression and existing failed-fetch closure safeguards remain.
- A single SQL verdict builder shared by filtering, facets and ranking; signed
  cursors also bind the Audience. List/detail marks link to escaped evidence,
  source, weight and extractor version. Missing evidence is explained explicitly.
- Offline `reassess --all`, interactive true-scope `label --job-id`, and `report`
  commands. `just evaluate` refreshes the report; `just check` includes golden,
  SQL parity, property, authorization and rendering regressions.

## Evaluation and limits

[Machine-readable evaluation](eligibility-evaluation.json) and frozen
`tests/gold/baseline.json` record 150 distinct real ATS excerpts from 23 companies.
Two reviewers labeled true scopes independently of extractor code; methods and
qualifications are in [review A](gold-review-a.md) and [review B](gold-review-b.md).
The complete labeled records, quotes and provenance live in
`tests/gold/jobs.jsonl`.

These are **agent-reviewed development labels**, not human-adjudicated or
held-out calibration. Extraction development used this set. Excerpts can omit
restrictions, countries/sources are imbalanced, and multiple audiences for the
same posting are correlated. Do not interpret these numbers as production
accuracy or validated odds of an individual being hired. The UI discloses this.

| Metric | Result |
| --- | ---: |
| Scope extraction accuracy | 94.0% (141/150) |
| Confirmed precision, all reference audiences | 97.47% (231/237) |
| Brier score on determinate binary scope outcomes | 0.00496 (1,279 observations) |

| Audience | Correct / Confirmed | Precision |
| --- | ---: | ---: |
| ZW | 7 / 7 | 100% |
| NG | 7 / 7 | 100% |
| KE | 7 / 7 | 100% |
| IN | 11 / 12 | 91.67% |
| BR | 6 / 6 | 100% |
| DE | 10 / 11 | 90.91% |
| GB | 21 / 21 | 100% |
| US | 73 / 75 | 97.33% |
| ZW + US/GB authorization | 89 / 91 | 97.80% |

All audiences meet the 90% acceptance floor. IN/DE do not yet meet the 95% target;
small supports make country-specific conclusions especially uncertain. Regression
checks enforce the floor per audience, overall baseline precision minus .02,
scope accuracy minus .05 and Brier increase at most .02, with at least 100 Confirmed
predictions. Expected verdicts are derived from true scope, never hand-assigned
country labels. Synthetic tests additionally cover minute offsets, boundaries,
unknown evidence, hiring modes, exclusions and authorizations.

### Reliability by decile

Unknown/approximate truth is excluded from binary outcomes. Empty bins remain
empty; no interpolation or invented 50% baseline is used. The concentration in
explicit 3%/97% predictions demonstrates why this is not a fitted calibration.

| Predicted interval | n | Mean prediction | Observed eligible |
| --- | ---: | ---: | ---: |
| 0.0–0.1 | 1,044 | 2.99% | 0.29% |
| 0.1–0.2 | 0 | — | — |
| 0.2–0.3 | 0 | — | — |
| 0.3–0.4 | 0 | — | — |
| 0.4–0.5 | 0 | — | — |
| 0.5–0.6 | 2 | 50.00% | 0.00% |
| 0.6–0.7 | 0 | — | — |
| 0.7–0.8 | 0 | — | — |
| 0.8–0.9 | 0 | — | — |
| 0.9–1.0 | 233 | 97.00% | 99.14% |

## Verification

- `just check`: Ruff lint/format, Pyright and 169 pytest cases, including all
  prior security/pipeline/web regressions and new scope/property/gold tests.
- SQL/Python labels, probabilities, rank and every minimum-label filter match
  for both true and extracted scopes across the full gold set and all reference
  audiences, plus synthetic probability/mode/timezone cases.
- Real Chromium: anonymous country-specific verdicts, evidence, local CSS,
  rank order, sign-in, history, keyboard state changes, mobile detail and native
  no-JavaScript notes/saved searches. No browser console/CSP errors.
- Visual review at 1500px: dense ledger and ruled evidence sections; no cards,
  purple hues, gradients, shadows, hover transforms, inline scripts or styles.
- [10k-row personalized benchmark](p4-search-benchmark.json): warm p95 51.58ms
  all-label order, 60.16ms Confirmed/Likely filter, 52.23ms text + eligibility.
  Includes page, count and all disjunctive facets, excludes HTTP/TLS and concurrent
  load. Materialized CTE stages and one aggregate UNION avoid repeated verdict
  computation. Original P3 benchmark is retained separately.
- Local catalog: 4,779 stored jobs reassessed offline with the final reference
  version. A model-version update appended 4,779 new assessments, then repeating
  reassessment changed **zero** jobs. History and earlier evidence remain intact;
  closure timestamps and last verification are not refreshed by reassessment.
- GitHub Actions configuration runs the same frozen uv environment and `just
  check`, including all regression gates. Action pins follow the
  [official uv integration guide](https://docs.astral.sh/uv/guides/integration/github/).
  No remote is configured, so a hosted CI execution is not claimed.

P0–P4 are suitable for private dogfooding. P5 deployment, public-readiness checks
and launch decisions have not begun. LLM fallback, company-country inference and
held-out outcome calibration remain in their later phases.
