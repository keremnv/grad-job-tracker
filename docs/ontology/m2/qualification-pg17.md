# M2 qualification on PostgreSQL 17

22 December 2026 · Base commit `2bb4a83e48bec82cf30c80c1238334c9ed39ec97` · Branch `qualify/m2-pg17`

The qualification used Python 3.13.12, HTTPX 0.28.1, psycopg 3.3.10, libpq 18.7 and MCP SDK 1.30.0. The repository's disposable Docker harness ran PostgreSQL 17.11 with pgvector 0.8.7. Acquisition requests used HTTPX MockTransport and synthetic fixtures.

```sh
python -m pip install -e '.[acquisition,chat-mcp]'
python -m unittest discover -s tests -v
PYTHON="$(command -v python)" scripts/test_postgres.sh
```

## Suite results

The offline suite passed all 382 tests at the pinned commit and after the changes, including all nine HTTPX acquisition tests.

The initial PostgreSQL run discovered 241 tests. It passed 232, failed three assertions, raised four errors, and skipped two opt-in real-model tests. All eight acquisition tests executed. Seven passed and one errored.

On the qualification fix commit `dcefa3e`, the PostgreSQL command exited 0. It discovered 241 tests, passed 239, and skipped only the two opt-in real-model embedding and MCP inference tests. All eight M2 integration cases executed and passed: repeated sightings and 304 replay, failed and positive-only coverage, invalid 304 fallback, supersession and retry, scope isolation, partial streaming, uncertain publication acknowledgement, and collector privileges and terminal receipts. The M1 upgrade integration test also passed. The Docker image ID was `sha256:45be284ad1755dfd78a649aa81b34913baf4e5aa7ce63cbdcdb0797cf05a6eea`.

## Findings and corrections

- **Acquisition permission test.** The collector's four permission and terminal-transition assertions ran before the test errored while opening the optional chat-role connection. The base harness does not provision that role. The payload read-denial assertion now runs inside the read-tools suite, which provisions the actual chat role through `chat_readonly.sql` and requires PostgreSQL's `InsufficientPrivilege` error.
- **Inherited calendar fixtures.** Six cases also failed during M1 qualification because the fixed November 2026 deadlines fell outside the default 30-day calendar lookback. The deadline fixture tests now explicitly choose a lookback that includes their fixed dates. This also makes expected-omission assertions exercise conflict and verification rules. Dedicated calendar window tests continue to exercise the default behavior.

Both corrections are test-only. They preserve production code, migrations, grants and workflow behavior. The M1 qualification report remains on `qualify/m1-pg17` at `b5c6833`.

## Standalone migration rehearsal

`validate_sql.py` passed on the pinned Docker image in an isolated container with networking disabled and a read-only checkout mount. It applied all 17 migrations, installed 0017 over a populated M1 fixture, exercised the collector's receipt transitions, and passed all six rejection checks.

```sh
docker run --pull never --rm --network none --user postgres \
  --mount "type=bind,src=$PWD,dst=/repo,readonly" --entrypoint python3 \
  jobwatch-postgres-vector:17.11-0.8.7 \
  /repo/docs/ontology/m2/validate_sql.py --pg-bin /usr/lib/postgresql/17/bin
```

## Scope

The results qualify the Greenhouse acquisition slice against synthetic transport and disposable PostgreSQL. Live provider behavior, production operations and abandoned-reservation reconciliation remain outside this run.
