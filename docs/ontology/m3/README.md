# M3 · Persistent Hamilton document analysis

22 December 2026 · First implementation slice, based on independently qualified
M2 commit `95edbb006e36050ddab5a3e578359e1a23e37536`. No production
deployment, live HTTP, model calls, remote agent access or scheduler change.

## Decision and execution model

Retain the C2/C3/C4/C7/B6 decisions. The real analysis DAG is ordinary typed
Python functions in `jobwatch.analysis.nodes`, executed by Hamilton 1.90.0:

```mermaid
flowchart TD
  S[source_document: immutable M2 listing record + capture member] --> P[projection]
  P --> A[annotated_document: Cassis XMI]
  P --> Q[qualification]
  A --> Q
  G[grade_codes] --> Q
  QC[qualification_contract] --> Q
  P --> T[timing]
  A --> T
  TC[timing_contract] --> T
  S --> D[direct_fields]
```

No second scheduler or proprietary computation DSL. Hamilton's documented
`NodeExecutionMethod` lifecycle interface receives the actual node and kwargs
at execution. The adapter derives an immutable invocation identity from
listing version, node name, code/dependency revision and **actual direct inputs**.
For a computed input, retain the upstream artifact identity and output digest;
for external references, retain digest and value (the source is an immutable
document/capture/member reference, not a duplicate raw record). Hamilton still
owns execution ordering, requested outputs, dependency resolution and graph
validation. There is no independent graph traversal engine or filesystem cache.
PostgreSQL is the durable cache and provenance authority.

Each successful invocation atomically commits its Transformation, Execution,
output Payload, AnalysisArtifact, relational upstream edges, relevant
DocumentVersions and supported typed assertions. New processes can look up
the exact invocation without rerunning the node. Check canonical output bytes,
hash, input manifest, transform revision and actual upstream edge set on read.
Same-key concurrent writes reconcile under an invocation advisory lock;
lost acknowledgement is reconciled by reading the exact invocation. Failure
records are separate, retryable and never evidence that a listing is closed
or a requirement absent. A failed branch does not block another branch.
No heavy analysis or HTTP in database publication locks.

Code/dependency revision includes source file hashes, descriptor bytes and
pinned library versions. Shared helper or persistence code changes may
conservatively invalidate several nodes; grade dictionary input changes
invalidate **qualification alone**. No automatic fine-grained helper-code
dependency discovery is claimed. Store grade dictionary and contract snapshots
in the actual input manifest, not just sha256. A deliberately changed
reference dictionary can produce new assertions for the same ListingVersion
without pretending the employer changed its wording.

## Evidence and mappings

Select an existing M2 positive sighting of the listing version, join to
published coverage and its complete original HTTP 200 representation (also
through a valid 304), verify the raw payload and retained record hashes,
match provider native identity and exact canonical parsed member bytes, and
pin the earliest compatible receipt and JSON pointer `/jobs/i`. No fabricated
captures for imported legacy records. The input document is the existing M2
retained parsed record; the full upstream response stays independently
accessible. Repeated observations of an unchanged version do not invalidate
analysis.

The format adapter handles plain text, literal or one-layer escaped HTML,
paragraphs, heading ancestry, nested list blocks, br, repeated text and link
anchors. Preserve original bytes and original field path; separately store the
recipe-local HTML path, ordered blocks and projection text. CAS uses three
selected DKPro Core 2.5.0 types and local source-block, cue, mention and binding
features. The original self-contained types are extracted from the pinned
segmentation archive (sha256
`dc872bc1b4d3eac29b70112b5978972875b25d277a7a41c67f00846063c7dd6d`);
license and notice accompany the descriptor. No JAR download during runtime.

The `qualification` and `timing` nodes consume the current CAS and projection;
validate the selected Ossie field ranges, required detail fields, vocabulary
and CAS features before execution. Check actual Hamilton graph ancestry
against the reviewed mapping contracts. Initial rules deliberately accept
complete labelled lines only, with exact cue, target, binding and heading
spans, explicit date precision, and checks for ambiguous heading context,
competing readings and adjacent alternative clauses. Grade mentions that
are not bound, compound alternatives, unsupported dates and unknown scope
remain in the unresolved/review envelope. They are not hard eligibility
filters. Direct fields retain source id, title, URL, update wording and
location without inventing a closing date or redundant claims. Only supported
non-review candidates publish a typed system_interpretation assertion. Source
locators refer back to the retained JSON field, while exact offsets identify
the derived projection (Unicode code points in Python/PostgreSQL; Cassis
serialises UIMA offsets for XMI). The output envelope retains evidence roles.
Cassis XMI is an immutable derived DocumentVersion as well.

Projection text and XMI are materialised separately for evidence-addressable
documents; their self-contained JSON outputs also retain those strings. This
can add storage overhead relative to manifest-only artifacts: measure before
a broad rollout. A 2 Mi-character source/projection limit, 20,000 blocks/links,
200 HTML nesting depth and 32 MiB encoded artifact limit bound this slice.
Source-field paths and block order do not claim original HTML byte offsets.
Link occurrences are retained in the projection envelope; formal discovery
publication remains later work. No broader extraction accuracy claim or
general eligibility solver.

## Ossie v0.3 physical crosswalk

The packaged [canonical v0.3 source](../../../src/jobwatch/analysis/graduate-job-watch.ossie.yaml)
retains every v0.2 concept unchanged and adds two. The archived v0.2 model
and migration 0016 remain intact. The physical mapping is derived from
ohi_linkml / LinkML generated structures with the same reviewed corrections
strategy as M1, not a new compiler.

| Logical relation | Physical mapping |
| --- | --- |
| AnalysisArtifact (artifact_id, execution, listing_version, input_manifest, output) | analysis_artifacts: text PK, typed unique Execution FK, existing UUID ListingVersion FK, JSONB rather than opaque String manifest, Payload FK |
| AnalysisArtifact.upstream | analysis_artifact_inputs: composite PK and self-referencing artifact FKs, no self edge; named inputs retained in JSON manifest |
| AnalysisFailure | analysis_failures: immutable failure identity, ListingVersion UUID FK, node, invocation fingerprint, safe reason and timestamptz |

Migration 0018 grants the existing local collector the narrow new INSERT
permissions needed for analysis, and local inspection SELECT. No runtime
UPDATE/DELETE or new owner/online-agent writes. Existing acquisition,
screening, verification, calendar, research and migration behavior are
unchanged. No automatic supersession or merge: independent interpretations
and listing version histories stay available. Explicit correction workflows
and active-release presentation remain separate work; a new extraction that
abstains does not erase an earlier claim.

## Usage and actual dependency inspection

Only after approval/qualification in a **disposable** development database,
explicitly select a published M2 listing version UUID:

```python
from jobwatch.postgres.publisher import Collector
from jobwatch.analysis.postgres import analyse_version

collector = Collector(actor="collector:m3-test")
# Configure the disposable runtime URL before constructing the collector.
report = analyse_version(collector, listing_version_uuid)
# Reprocess one branch with an explicitly revised dictionary:
report = analyse_version(collector, listing_version_uuid,
                         grade_codes={"2:1": "UK_2_1", "2:2": "UK_2_2"},
                         outputs=("qualification",))
```

Run several selected versions by calling the same function; do not introduce
a new live scheduler yet. The first slice reloads the qualifying board body
per version and checks the exact member; batch reuse of board parsing is a
measured future optimisation. Hamilton diagnostics in local logs can include
public source inputs on failure; persistent failure receipts contain only
internal classifications. If the database itself is unreachable a failure
receipt cannot be guaranteed.

Use ordinary recursive SQL to inspect **actual** upstream executions:
```sql
WITH RECURSIVE ancestors(id) AS (
  SELECT artifact_id FROM jobwatch.analysis_artifacts WHERE artifact_id = :artifact_id
  UNION
  SELECT i.upstream_artifact FROM ancestors a
  JOIN jobwatch.analysis_artifact_inputs i ON i.artifact_id = a.id
)
SELECT a.artifact_id, t.definition_key, t.revision, e.executed_at,
       a.input_manifest, a.output
FROM ancestors x JOIN jobwatch.analysis_artifacts a ON a.artifact_id=x.id
JOIN jobwatch.transformation_executions e ON e.execution_id=a.execution
JOIN jobwatch.transformations t ON t.transformation_id=e.operation;
```
Select a specific artifact or successful interpretation at an as-of cutoff
via `e.executed_at`; actual assertions join on `assertions.produced_by`.
For "latest successful extraction" per version and family, order by
`e.executed_at DESC, a.artifact_id` and select one successful artifact. This
is an extraction projection, not a correction or a declaration of world truth.

## Qualification

See the [independent PostgreSQL 17 qualification](qualification-pg17.md) for the full repository and migration results.

Initial implementation rehearsal:

- 87 available offline tests passed, including 12 new analysis tests. The
  full repository checkout has more tests (382 in M2); this local checkout
  is intentionally partial. Real Hamilton + Cassis were used. Five nodes
  initially executed; on identical replay zero; on grade dictionary change
  only qualification; timing-only request executed projection, CAS and timing.
  A source change recomputed all descendants. Injected node failure left the
  independent timing branch complete; retry executed only the failed node.
- The current M3 XMI round-tripped through Java UIMA 3.6.1, preserving text,
  non-BMP offsets, blocks, headings and all three cue/target bindings.
- v0.3 validated against pinned Ossie schema, imported via
  neverblink-linkml 0.19.3 and LinkML 1.12.2, with no import warnings/errors.
  Existing recommended-slot and missing-tree-root lint warnings remain.
  Generated both entities and the upstream association; 32 entities total.
  All v0.2 concepts remained identical.
- `validate_sql.py --partial-pg16 --pg-bin PATH` applied 16 of the 18
  actual migrations (0004 and 0014 omitted due to local PG16.2/pgvector
  limitations), over a populated fixture. Actual collector writes of
  artifacts, dependency edges, documents, support and typed claims passed,
  as did seven deliberate permission/constraint rejection cases.
  This is a migration/role probe, not the Python publisher integration.
- Five actual PostgreSQL integration tests were discovered but skipped
  during the initial rehearsal because that environment lacked Docker and psycopg.

```bash
python -m pip install -e '.[analysis,acquisition,chat-mcp]'
python -m unittest discover -s tests -v
PYTHON="$(command -v python)" scripts/test_postgres.sh
```

Check all five M3 tests execute. Run `docs/ontology/m3/validate_sql.py`
against the same pinned PG17 image in isolated single-user mode, without
`--partial-pg16`. Optional reproductions: `validate_ontology.py --ossie-schema
PATH` uses the same pinned schema and generator as v0.2, and
`roundtrip.py --uima-jar PATH --slf4j-jar PATH` uses the pinned local UIMA and
SLF4J jars. Do not deploy or merge automatically.
