# M4 qualification on PostgreSQL 17

22 December 2026 · Base commit `c0e22b2487b22404074c1acb07e1701c9ae570fd` · Branch `qualify/m4-pg17`

The disposable Docker harness used PostgreSQL 17.11 and pgvector 0.8.7.
The host used Python 3.13.12, psycopg 3.3.10, libpq 18.7, Hamilton 1.90.0,
Cassis 0.12.0, HTTPX 0.28.1 and MCP SDK 1.30.0. The test data and model
receipts were synthetic. Real-model tests were disabled.

```sh
python -m pip install -e '.[analysis,acquisition,chat-mcp]'
python -m unittest discover -s tests -v
PYTHON="$(command -v python)" scripts/test_postgres.sh
```

## Integration defect and correction

All four M4 cases initially errored in `load_records` before PostgreSQL
received the query. In a parameterized psycopg call, the literal wildcard
in `LIKE 'workday:%'` was parsed as a placeholder. Commit `635c1d9` uses
PostgreSQL's equivalent literal prefix predicate, `starts_with`, preserving
the Workday field selection and bound UUID array. No migrations or matching
rules changed. All four cases then passed in a focused disposable run.

## Complete PostgreSQL suite

The initial run discovered 250 tests. It passed 244, raised the four M4
errors above, and skipped two opt-in real-model tests. The corrected run
exited 0 with 248 passed and the same two skips. All four M4 cases executed
and passed in the full rerun. They cover candidate population and pair
reuse, hybrid and reconciliation shadow artifacts, both M3 timing edges
and the explicit cycle veto, and scope constraints and permissions.

The corrected run used image
`sha256:a11b4ea2bb0d6f1d276a0d3c3b3cd446a905a4b9310108e4bc9ac9fe575080b2`.

## Offline suite and SQL rehearsal

The complete offline suite passed all 406 tests before and after the fix,
including all 12 M4 offline tests.

The standalone SQL rehearsal ran in the pinned image without networking.
All 19 migrations applied over the populated M1/M2/M3 fixture and all twelve
rejection checks passed. It verified collector pair and whole-population
writes and exercised the associated scope, integrity, and grant guards.

```sh
docker run --pull never --rm --network none --user postgres \
  --mount "type=bind,src=$PWD,dst=/repo,readonly" --entrypoint python3 \
  jobwatch-postgres-vector:17.11-0.8.7 \
  /repo/docs/ontology/m4/validate_sql.py --pg-bin /usr/lib/postgresql/17/bin
```

The [separate experiment preparation report](experiment-preparation.md)
records the C5 review coverage, remaining label gaps and employer and time
holdout protocol. No paid model comparison was run.
