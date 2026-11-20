# P3 implementation research

Checked 2026-11-20 against primary documentation and the local installation.
Recommendations below are implementation choices, not upstream guarantees.

## Search maintenance and ranking

The baseline is ordinary `content=''`, not `contentless_delete=1`. Ordinary
contentless tables require explicit rowids and do not support direct UPDATE,
DELETE or replacement. Delete index entries using the special `'delete'` INSERT
with the **exact original** title/company/description/tags; inconsistent text can
corrupt matching. Update is therefore delete-old then insert-new. Keep default
column sizes for BM25. [SQLite contentless tables](https://www.sqlite.org/fts5.html#contentless_tables),
[delete command](https://www.sqlite.org/fts5.html#the_delete_command),
[column sizes](https://www.sqlite.org/fts5.html#the_columnsize_option).

Project recommendation: make backfill and all triggers use identical NULL/tag
normalization. Job UPDATE deletes OLD fields with OLD company's name, then
inserts NEW fields with NEW company's name. Company rename needs its own trigger:
delete each affected job using OLD company name, then insert using NEW name.
Install triggers and backfill transactionally. Rebuild contentless indexes from
the authoritative jobs/company projection using delete-all plus INSERT SELECT.

Weights follow physical columns. For this schema,
`bm25(jobs_fts,10,5,1,2)` gives title > company > tags > description. Scores sort
ascending. Hidden `rank` can map to `bm25(10,5,1,2)` using `rank MATCH`; ordering
by rank can outperform ordering by the function. [SQLite BM25](https://www.sqlite.org/fts5.html#the_bm25_function),
[rank mapping](https://www.sqlite.org/fts5.html#sorting_by_auxiliary_function_results).

Local isolated probe: Python **3.15.2**, SQLite **3.53.1**. Both forms succeeded:

```sql
SELECT rowid, bm25(f,10,5,1,2) AS score
FROM f WHERE f MATCH 'python' AND score > -1 ORDER BY score,rowid;

SELECT rowid, rank FROM f
WHERE f MATCH 'python' AND rank MATCH 'bm25(10,5,1,2)'
  AND rank > -1 ORDER BY rank,rowid;
```

Do not assume SQLite rejects result aliases in WHERE or require a materialized
CTE without measuring. The above is an observation of the target SQLite, not a
portable SQL recommendation. A materialized scored CTE also succeeded locally.

Use deterministic cursor tuples and fetch page-size+1. Suggested orders:
`(rank ASC,id ASC)`, `(effective_posted_at DESC,id DESC)`, and
`(salary_sort DESC,id DESC)`. For rank, next-page comparison is score greater
than cursor score, or equal score and greater ID. Serialize floats losslessly;
bind cursors to normalized query/filter/sort state and reset on state changes.
Salary order needs explicit currency/period semantics and a non-NULL sort key;
never imply raw amounts in different currencies/periods are comparable.
These are project recommendations. SQLite documents row-value comparisons for
seek pagination and warns that NULL affects comparison; matching indexes can
avoid separate sorting. [SQLite scrolling windows](https://www.sqlite.org/rowvalue.html#scrolling_window_queries),
[ORDER BY optimization](https://www.sqlite.org/optoverview.html#order_by_optimizations).

Benchmark the real filtered query at 10k rows, broad and rare MATCH, first/later
pages and all three orders; record EXPLAIN QUERY PLAN. Rank changes when corpus
statistics change, so cursor pagination alone cannot promise a snapshot during
ingestion.

## HTMX 2.0.11 history

History misses request the pushed URL with
`HX-History-Restore-Request: true` and require full-page HTML. Configure
`historyRestoreAsHxRequest:false`; independently guard server fragment rendering
with `HX-Request == true AND HX-History-Restore-Request != true`. Version 2.0.11
defaults the former setting to true. With this project's disabled history cache,
Back must work through the full-document route.
[HTMX history docs](https://htmx.org/docs/#history),
[pinned 2.0.11 source](https://github.com/bigskysoftware/htmx/blob/v2.0.11/src/htmx.js#L3192-L3218).

Project recommendation: keep q, filters, sort, cursor and selected job together
in every pushed URL and ordinary href. Direct GET, reload and Back must rebuild
the same browse state. For fragment responses, prefer swapping the entire browse
region when selection affects both row and detail; narrow detail swaps otherwise
need explicit selected-row/focus synchronization. Test desktop and narrow view,
Back/Forward with cache disabled, and the same paths with JavaScript disabled.

## Lighthouse accessibility execution

Observed machine: Node **26.12.1**, npm **11.20.0**, Chrome **158.0.8127.37** at
`/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`; no `lighthouse`
on PATH. No `.env` was read. Current CLI docs require Node 22+ and support
`--only-categories`, JSON/HTML output and `--port`.
[Official CLI](https://github.com/GoogleChrome/lighthouse#using-the-node-cli).

Use a temporary CLI install outside the application dependency/build chain.
For authenticated `/profile`, launch a separate Chrome with
`--remote-debugging-port=9222 --user-data-dir=/tmp/actually-remote-p3-chrome`,
log in to the local fixture application there, then attach the CLI:

```sh
lighthouse http://127.0.0.1:8000/profile --port=9222 \
  --disable-storage-reset --only-categories=accessibility \
  --output=json --output=html --output-path=/tmp/p3-profile
```

Lighthouse officially documents attach-and-preserve-storage for authenticated
audits. Chrome 136+ requires a non-default data directory for remote debugging.
[Authenticated-page recipe](https://github.com/GoogleChrome/lighthouse/blob/main/docs/authenticated-pages.md),
[Chrome debugging change](https://developer.chrome.com/blog/remote-debugging-port).

Project recommendation: audit home, search/filter, populated job detail and
authenticated profile in both layouts/themes as appropriate; retain URL,
Lighthouse/browser versions, score and failing audit IDs. Check final URL and
page identity so a sign-in redirect cannot masquerade as profile coverage.
The score is a weighted automated result; manual audits do not contribute.
Keyboard operation, focus after swaps and no-JS navigation remain separate
acceptance evidence. [Accessibility scoring](https://developer.chrome.com/docs/lighthouse/accessibility/scoring).
