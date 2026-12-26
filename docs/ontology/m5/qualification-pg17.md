# M5 qualification on PostgreSQL 17

23 December 2026 · Base commit `93f619bdec03ef06688a85bed9f1c764967c2e6a` · Branch `qualify/m5-pg17`

**The replay works on the whole retained corpus: 11,070 of 11,070 versions completed, no source row changed, and reruns wrote no
new rows. It is not yet useful for research.** It published 112 timing claims, all from two employers, and no
qualification claims. It also doubles the database and makes the backup about 2.7 times larger.

Environment: PostgreSQL 17.11, pgvector 0.8.7, Python 3.13.12, psycopg 3.3.10, Hamilton 1.90.0, Cassis 0.12.0,
HTTPX 0.28.1, MCP SDK 1.30.0. No production change, live collection or model call.

## Test suites

| Check | Base commit | After corrections |
| --- | --- | --- |
| Offline suite | 428 of 429, 1 error | 429 of 429 |
| `scripts/test_postgres.sh` | 253 run: 248 passed, 2 failed, 1 error, 2 skipped | 253 run: 251 passed, 2 skipped |
| `validate_sql.py`, 20 migrations, 19 rejection checks | pass | pass |

The corrected run used image `sha256:67c3d5db98305dbb87cfbec865bf9e77b491b1b2e8afa12c23b1f7b57fdaaa68`. The two skips are the opt-in real-model tests. All three M5 PostgreSQL tests passed in the first run too.

### Corrections

1. **Agent schema overview too large (product defect).** Migration 0020 adds eight views. `sql_schema()` without a table name then
   exceeded its 128 KiB response limit and returned `response_too_large`; on the restored database it needed 135,909 bytes. This broke
   two tests. The overview now lists `not_null`, `generated` and `identity` only when set, and its note says so: 85,513 bytes. The limit
   is unchanged and `sql_schema(table=...)` still returns every flag. A client that reads those keys from the overview must treat a
   missing key as unset.
2. **Schema test.** Its list of expected views lacked the eight M5 views.
3. **M4 experiment test.** `tests/test_m4_er.py` imported `results` after removing its folder from the path, so it passed only with
   an extra `PYTHONPATH`.

## Rehearsal method

[`rehearsal.py`](rehearsal.py) restored the production backup of 22 December 2026, 12:00 UTC, already held locally for M4, into a container without
networking. Only seven public tables were loaded. Applications, triage, leads, audit rows, agent submissions and discovery tables
stayed empty, so **preservation of owner rows was not tested on real data**. Original roles, grants and foreign keys were kept,
and the replay ran as `jobwatch_collector`.

- All seven tables matched the backup manifest's row digests. Migrations 0016 to 0020 then applied in 0.2 s and changed none of the rows in the six data tables.
- The snapshot predates M2 capture, so every version used the `retained_only` route. `qualified_capture` has only synthetic coverage.
- The 100 versions cover all 11 provider/origin cells, 31 boards, size extremes, replaced NULs and several versions of the
  most-revised listings. The 1,000 contain those 100, and the full set contains both.

## Results

| Stage | Versions | Workers | Wall time | Nodes executed | Nodes reused from earlier stages | Database growth |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 100 | 1 | 33 s | 500 | 0 | 4.2 MB |
| 100, identical rerun | 100 | 1 | 21 s | 0 | 500 | no rows |
| 1,000 | 1,000 | 8 | 38 s | 4,500 | 500 | 34.1 MB |
| 1,000, identical rerun | 1,000 | 8 | 26 s | 0 | 5,000 | no rows |
| All | 11,070 | 8 | 442 s | 50,350 | 5,000 | 305.6 MB |
| 100, one grade code changed | 100 | 4 | – | 100 | 400 | 200 rows |

Nodes are counted once per version. Projection and annotation are also looked up again inside each run, because
each output is a separate Hamilton execution. The first 100 and its rerun, and the 1,000 rerun, overlapped the PostgreSQL test suite, so
their times are slightly pessimistic.

### Coverage

| Provider | Collector | Git import | Legacy index |
| --- | ---: | ---: | ---: |
| Ashby | 2,520 | 9 | 118 |
| Greenhouse | 6,407 | 26 | 343 |
| Lever | 857 | 22 | 495 |
| Workable | 82 | – | – |
| Workday | 191 | – | – |

Every version has all five artifacts and non-empty projected text. There were no source, node or stored failures.

**Execution coverage is not extraction coverage:**

- **Timing:** 112 claims on 70 versions, all Greenhouse, from Graphcore and Monzo. They use five distinct wordings, for example
  "Application deadline: Midnight, 29th November 2026". Another 861 date mentions on 593 versions stayed unresolved.
- **Qualification:** no claims. 70 grade mentions on 62 versions stayed unresolved.
- All five wordings support their stored values. Each claim has linked support, and every stored quote matches its projected text.

This confirms the gap the [pilot](PILOT.md) reported. A missing claim says nothing about the advert.

### Storage

- **Database:** 346 MB to 691 MB, about 31 KB per version. Payloads take 149 MB of the growth and artifact records 63 MB; most of the rest
  is lineage tables and their indexes.
- **Write-ahead log:** 532 MB over the three stages.
- **Compressed dump of the restored data:** 61.9 MB to 164.6 MB. This would recur in every 12-hourly backup.

### Runtime

- Median 0.32 s per version, slowest 0.53 s, about 25 versions per second with 8 workers and at most 129 MB per worker.
  One worker would need about one hour.
- **About three quarters of the time on reused versions is repeated parsing of the same ontology YAML** in `contracts.validate` (profiled on 20 versions).
  Caching it would be a small change. It was left alone because editing `contracts.py` changes the revision of the qualification and timing nodes.
- The example research queries and full claim views took 0.3 s or less as `jobwatch_owner`.

### Preservation

- The six public data tables had identical row digests after every stage.
- Every earlier artifact and claim kept its output, time and order. PostgreSQL recorded no update or delete in any `jobwatch` table.
- Changing one grade code re-executed only the qualification node and kept the earlier artifacts.
- The replay created no captures, fetch attempts or observations.

## Before any production backfill

1. **Improve extraction first**, against independent labels. A backfill now would store about 345 MB for 112 claims from two employers,
   and revised code would add a second set of artifacts.
2. **Decide whether to keep every intermediate artifact**, given the database and backup growth.
3. **Cache the ontology parse** in the same change as the extraction work, so node revisions change once.
4. **Replay off the 2 GiB database host**, or measure it there first. These timings come from an 18-core workstation.

## Reproduce

```sh
python -m pip install -e '.[analysis,acquisition,chat-mcp]'
python -m unittest discover -s tests
PYTHON="$(command -v python)" scripts/test_postgres.sh
docker run --pull never --rm --network none --user postgres \
  --mount "type=bind,src=$PWD,dst=/repo,readonly" --entrypoint python3 \
  jobwatch-postgres-vector:17.11-0.8.7 \
  /repo/docs/ontology/m5/validate_sql.py --pg-bin /usr/lib/postgresql/17/bin
R="python docs/ontology/m5/rehearsal.py --work PRIVATE_DIR"
$R restore BACKUP.dump MANIFEST.json && $R freeze
$R run 100 && $R run 1000 --workers 8 && $R run all --workers 8 && $R queries
docker rm -fv jobwatch-m5-rehearsal
```

Manifest SHA-256: 100 `e4f08a82…cb952`, 1,000 `862d0ec2…04f02`, all `b9ba2baa…38f8c`. Manifests, receipts and reports stay outside Git.
