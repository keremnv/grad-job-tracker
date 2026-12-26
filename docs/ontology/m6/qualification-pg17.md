# M6a qualification on PostgreSQL 17

23 December 2026 · Base commit `1be23b62e0f0ac50a4978c44c0edf1e079da8518` · Branch `qualify/m6-pg17`

**M6a passes after two corrections, but do not import into production yet.** The first registration row would make the
12-hourly production backup fail (blocker 1). On a disposable restore, 10,274 real source rows registered exactly once, matched their files, and
survived a killed import, two racing importers and a full replay.

Environment: PostgreSQL 17.11, pgvector 0.8.7, Python 3.13.12, psycopg 3.3.10. No production change, live crawling, deployment or model call.

## Test suites

| Check | Base commit | After corrections |
| --- | --- | --- |
| Offline suite | 435 of 435 | 435 of 435 |
| `scripts/test_postgres.sh` | 240 run: 2 failures, 33 errors, 2 skipped | 257 run: 255 passed, 2 skipped |
| `rehearse_sql.py`, 21 migrations, 6 rejection checks | pass | pass |

The four M6 PostgreSQL tests passed in the first run too. The base run counted fewer tests because one class failed during setup. The two skips are the
opt-in real-model tests. Final image: `sha256:60a3123be97f316f66731c5ba5ca6ce01a9e0698309c81686afb40abf0d42d29`.

### Corrections

1. **Importer table list (product defect, all 35 problems).** `importer.check_migrations` did not know the three tables added by 0021, so import,
   reconciliation, backup and restore checks refused any migrated database. They are now expected from migration 21 onwards.
2. **GOV.UK identifiers were never read (product defect, not caught by the tests).** The organisations API puts `content_id` inside `details`; the adapter
   read only the top level. On the real snapshot, 0 of the first 500 rows got an identifier. Now 1,274 of 1,274 do, and a test covers the nested form.
   `REVISION` stays `employer-seeds-v1` because nothing has been imported outside disposable databases.

## Real-data rehearsal

[`rehearsal.py`](rehearsal.py) restored the public posting tables of the 22 December 2026 production backup, already held locally, into a container
without networking. Imports ran as `jobwatch_collector` and reviews as `jobwatch_owner`. Owner tables stayed empty, so preserving real owner rows was not tested.

| Snapshot (downloaded earlier on 23 December) | Licence | Rows used | Registered | With identifier | With website hint |
| --- | --- | ---: | ---: | ---: | ---: |
| Gender pay gap 2025 | OGL v3.0 | first 3,000 of 11,212 | 3,000 | 2,613 | 0 |
| GOV.UK organisations | OGL v3.0 | all 1,274 | 1,274 | 1,274 | 0 |
| ATS company inventory | MIT / CC0 | 3,000, sampled from six systems | 3,000 | 0 | 0 |
| Stapply UK postings | CC0 (compilation) | 3,000, sampled from four systems | 3,000 | 0 | 1,736 |

The last two are CSV extracts prepared from Parquet, so their digests describe the extract. Observation times are the recorded download times.

| Requirement | Result |
| --- | --- |
| Provenance | A separate parser compared every registration with its source row on 11 points: name, identifier, retained fields, payload digest, exact quotes, source, time, actor and absence of an invented capture. No missing, duplicate or mismatched rows |
| Data minimisation | Only the allowlisted fields were stored. The pay gap file's responsible person and full address were not |
| Resumability | An import was killed with `SIGKILL` after 624 commits, with its cursor at 500. No partial registration remained. The restart reused 124 rows and added 2,876 |
| Concurrency | Two importers raced over the same 3,000 rows: 1,776 and 1,224 inserted, none twice |
| Idempotency | A full replay inserted 0, reused 10,274 and left every written row identical |
| Changed input | Resuming against an altered file was refused |
| Reviews | A stale review was refused. A disputed review kept its earlier claim and blocked new ones. Two real identifiers went through the claim path. These reviews were fixtures, not identity decisions |
| Preservation | Sources, runs, postings, versions and events were unchanged. No row in any `jobwatch` table was updated or deleted. No board, discovery outcome or capture was created |

The import took 6.6 s in total and the replay 1.1 s, on an 18-core workstation. The database grew by 31.1 MB, about 3.0 KB per registration.

## Before a production import

1. **Blocker: backups fail once any registration exists.** `database_backup.fingerprint` calls the importer's check, which deliberately refuses a database
   with ontology rows. On the rehearsal database it raised `Ontology records exist; legacy-only import/reconciliation is not supported`.
   This dates from migration 0016 and affects any ontology row, including M5 results. The backup needs its own schema check. Its fingerprint must also
   list the tables from 0016 to 0021, because a restore check would currently not compare them. Not changed here, as it alters the production backup contract.
2. **A refreshed file registers every unchanged row again.** The snapshot digest is part of the registration ID: 100 unchanged rows in a changed file
   gave 100 new registrations. A full pay gap refresh would add about 34 MB, and the roughly 200,000-row inventory about 600 MB. Decide on a
   per-row identity, or on retention, before scheduling refreshes.
3. **The review queue holds rows, not employers.** The 3,000 postings came from 1,181 distinct names. Reviews need grouping first.
4. **Matching finds little automatically.** By exact name, 137 of 10,274 rows matched one of the 82 existing employers, and 130 of those were postings.
   Postings never use the board signal, because the adapter does not read the board from the posting URL.
5. **Nothing writes `discovery_outcomes.employer` or `employer_website` yet.** 0021 only makes them possible.

The overlap with the local identity branch is covered in [IDENTITY_RECONCILIATION.md](IDENTITY_RECONCILIATION.md).

## Reproduce

```sh
python -m pip install -e '.[analysis,acquisition,chat-mcp]'
python -m unittest discover -s tests
PYTHON="$(command -v python)" scripts/test_postgres.sh
docker run --pull never --rm --network none --user postgres \
  --mount "type=bind,src=$PWD,dst=/repo,readonly" --entrypoint python3 \
  jobwatch-postgres-vector:17.11-0.8.7 \
  /repo/docs/ontology/m6/rehearse_sql.py --pg-bin /usr/lib/postgresql/17/bin
R="python docs/ontology/m6/rehearsal.py --work PRIVATE_DIR"   # short path: it holds a Unix socket
$R restore BACKUP.dump MANIFEST.json && $R run SNAPSHOTS.json
docker rm -fv jobwatch-m6-rehearsal
```

Snapshots, cursors and the full report stay outside Git.
