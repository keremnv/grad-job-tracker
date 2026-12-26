# M3 qualification on PostgreSQL 17

22 December 2026 · Base commit `207f5606cffc29925ff574acf34a65c161a6b670` · Branch `qualify/m3-pg17`

The qualification used PostgreSQL 17.11, pgvector 0.8.7, Python 3.13.12,
psycopg 3.3.10, libpq 18.7, HTTPX 0.28.1, MCP SDK 1.30.0,
Hamilton 1.90.0 and Cassis 0.12.0. All application data came from synthetic
fixtures, with HTTPX MockTransport for acquisition. Real-model tests were
left disabled.

```sh
python -m pip install -e '.[analysis,acquisition,chat-mcp]'
python -m unittest discover -s tests -v
PYTHON="$(command -v python)" scripts/test_postgres.sh
```

## Offline and integration results

All 394 offline tests passed, including the 12 analysis tests. Dependency
verification with `pip check` passed.

All five M3 cases passed in a focused run through the disposable harness.
They covered durable Hamilton execution and selective cache invalidation,
review-only results with zero assertions, version and repeated-sighting
history, independent failure and retry, and artifact immutability and
refusal to fabricate evidence for legacy rows. The Hamilton exception
trace in the retry case came from a deliberate fault injection.

The complete PostgreSQL suite exited 0 with 246 discovered, 244 passed,
and two skipped. The skips were the opt-in real-model embedding and MCP
inference tests. All five M3 tests ran and passed again in the full suite.
The Docker image ID was
`sha256:e89d8f5d5448ab52dae0b31a9f16ea4e30a4f3d0a00ff72beec5b3505781a4d0`.

No integration defects surfaced, so the qualification commit records results
only. The runs cover local, synthetic behavior. Live provider behavior and
production rollout remain outside this qualification.

## Standalone SQL rehearsal

The rehearsal applied all 18 migrations, including 0018 over a populated
M1/M2 fixture. It verified collector writes of artifacts, dependency edges
and typed claims. All seven rejection checks passed. They covered collector
updates to artifacts and assertions, collector deletion of failure receipts,
self and missing-upstream edges, owner deletion of edges, and chat-role reads
of artifacts.

```sh
docker run --pull never --rm --network none --user postgres \
  --mount "type=bind,src=$PWD,dst=/repo,readonly" --entrypoint python3 \
  jobwatch-postgres-vector:17.11-0.8.7 \
  /repo/docs/ontology/m3/validate_sql.py --pg-bin /usr/lib/postgresql/17/bin
```
