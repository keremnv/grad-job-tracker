# M2 · Bounded acquisition, evidence and observation history

22 December 2026. **Implementation slice, not deployment qualification.**
Base: M1 `cf9e9be5d3b5d66dc31def1fbc2b6ff634d41dfc`. No live requests,
production credentials, AWS resources, owner writes or scheduler changes were
used. The main branch and existing collectors remain untouched.

## Implementation and interface

The first integrated provider is Greenhouse's existing public JSON enumeration.
Install `.[acquisition]` for HTTPX and psycopg. The opt-in Python interface is
`Collector.collect_source_captured(source_id)`; its optional HTTPX transport
argument is designed for offline tests. Do not point this interface at a live
store until the rollout is separately approved. The existing
`Collector.collect_source`, provider contracts and scheduler are not switched
over. No fallback to legacy uncaptured HTTP occurs.

1. Register the original operational `collection_runs` row and its
   `acquisition_runs` extension, plus a versioned, scoped `acquisition_plan`.
   The same run UUID and run order remain authoritative.
2. Commit a fetch reservation before the HTTP dispatch. Keep sockets and model
   calls outside source/publication locks. Every dispatch counts, even if a
   crash leaves only an unresolved reservation.
3. Stream through HTTPX with a fixed public endpoint, GET, pinned Accept and
   identity encoding, environment proxies disabled and no redirect following.
   Retain complete or bounded partial bytes in content-addressed PostgreSQL
   `payloads`, and selected response metadata in attempts/representations.
   Verify byte equality on reuse in addition to the SQL SHA-256/length check.
   Preserve relevant metadata and record omitted header names (not values).
4. Use only an earlier published and validated complete 200 representation
   from the same plan, resource and variant for conditional requests. A valid
   304 requires compatible metadata and an echoed matching strong ETag. It
   retains its own attempt, points at the earlier capture, and replays the
   original bytes through the current provider validator. An unusable 304
   permits exactly one unconditional retry. No new empty payload for a 304.
5. Parse and validate the original bytes using the existing provider contract.
   Use the current normalizer and screener on all valid vacancies. The
   original parsed evidence, material events and posting versions remain intact.
6. Under the existing source-first publication locks, atomically commit the
   operational receipt, corresponding acquisition terminal receipt, coverage
   assessment, evidence associations and per-listing observation rows.
   Every successful repeat sighting is recorded even if the version and raw
   payload deduplicate. Coverage is recorded even for an empty board.
   A failed/positive-only run cannot make a previous listing absent. A
   changed or unproven prior scope suppresses negative entitlement while
   preserving valid positives. Stale publication is superseded and retains
   evidence/coverage, without advancing the listing projection.
7. Positive observations reference their exact retained parsed posting
   version; the bridge creates a DocumentVersion referencing its immutable
   evidence rather than copying or inventing an HTTP body. The source envelope
   is accessible through the observation/coverage/capture chain. CAS/derived
   document generation and formal mappings belong to M3.

## Initial boundaries and defaults

These deliberately conservative defaults are implementation choices, not
permanent requirements. Request cap 2 (only for 304 fallback), cumulative
retained body cap 16 MiB, 60-second elapsed budget checked before dispatch and
during streaming, 10-second HTTPX operation timeout. An already delivered
socket chunk can exceed the remaining body budget; received-byte receipt
counts that chunk, but the stored prefix is bounded. The elapsed budget is
not a hard process-kill deadline. Identity encoding is explicitly requested;
an unsolicited compressed response is retained but rejected for interpretation.
Redirects, 429s and malformed bodies are retained/failed rather than silently
retried. Header values outside the small whitelist or over 2048 characters
are omitted. No Playwright, WARC export, multi-provider adaptation or changed
scheduling in this slice. Revisit encoded/decoded compression support and
redirect policies when a measured provider need exists.

The transport's dispatch timestamp is a conservative lower bound (committed
reservation time); it is only populated after a dispatch returns. Receipt
time is the database timestamp at retention. A process crash between
reservation and receipt leaves a reserved attempt and running operational
receipt, neither a successful nor a failed HTTP observation. Automated
reconciliation of abandoned reservations remains outstanding.

Migration 0017 grants the existing local collector only the new writer
permissions required by this adapter. Terminal acquisition and attempt rows
are single-transition records; payloads, captures, coverage, observations and
document links have no runtime update/delete permissions. Owner and online
agent permissions are not expanded. Existing M1 test exercises the unchanged
migration prefix explicitly; its intentional fixture corruption is not run
against the M2 terminal guards. No M1 migration was altered.

## Qualification

See the [independent PostgreSQL 17 qualification](qualification-pg17.md) for the repository-side runs. The initial implementation rehearsal is summarised below.

- Actual HTTPX 0.28.1 MockTransport: nine new offline tests passed (byte
  fidelity, sanitisation, 304 revalidation/fallback/cap, partial body,
  malformed/media/encoding/length failures, weak or varying validator,
  fixed scope). The available checkout's 75 offline unit tests passed.
- Disposable embedded PostgreSQL 16.2: `validate_sql.py --partial-pg16
  --pg-bin PATH` passed 15 of the 17 migrations, including 0016 and 0017,
  with a populated M1 fixture at the upgrade. Full receipt transition, actual
  role permissions, and six deliberate rejection cases passed. Migrations
  0004 and 0014 were excluded because this environment lacks the pinned
  PostgreSQL 17.11/pgvector 0.8.7 target. This is not PG17 qualification.
- Eight integration tests in `tests/postgres/test_acquisition.py` exercise
  the actual PostgreSQL publisher and HTTPX mock transport, including exact
  repeat/304/absence/reappearance, invalid and partial coverage, retry and uncertain COMMIT,
  supersession, scope changes, grant/terminal constraints and M1 audit.
  They were discovered but **not executed** here (no disposable Docker
  harness or psycopg). The full repository-side suite is the next gate.
- The source envelope link, historical membership and absence entitlement
  are covered by these tests; no production corpus evaluation yet.

From a clean repository-side branch and disposable test environment, not the
production host:

```bash
python -m pip install -e '.[acquisition]'
python -m unittest discover -s tests -v
PYTHON="$(command -v python)" bash scripts/test_postgres.sh
```

Ensure the eight acquisition integration cases execute rather than skip; report
the exact commit, migration count, test totals and failures. Keep M1
qualification independent; reconcile any M1 fixes before integrating M2.
Do not deploy or merge automatically. The next slice is M3:
JSON/HTML-to-CAS representation and formal UIMA/Cassis-to-Ossie mappings
over retained source evidence, with Hamilton orchestration/replay.
