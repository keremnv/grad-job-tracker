# C7 · Integrated evidence and revision replay

20 December 2026 · Isolated architecture experiment

Keep PostgreSQL and Hamilton for the next slice. The test found a source projection bug and a missing scope check. Neither requires another service. Prioritise a labelled set of heading, date and qualification examples before widening automatic publication.

## What ran

Five synthetic versions of three listings combine Lever-style JSON lists and escaped HTML. The C2 adapter preserves line breaks, headings and source paths. Cassis serialises the CAS to XMI. Hamilton executes C3 mappings before and after that round trip and checks equality. The runner generates C1 DDL through ohi and LinkML, adds C1 constraints, stores typed assertions and supporting quotes, and executes C4 diagnostics. Test-only tables retain the canonical JSON, projected text and extraction envelopes.

Two Manchester listings share a verified application route. A Dublin listing with the same title has its own route. SQL compares the affected opportunities with a full as-of query at each cutoff. Both paths use the same resolution policy, so explicit expected dates and fault injections serve as additional checks.

| Cutoff | Manchester graduate dates in January 2027 | Cause |
| --- | --- | --- |
| 1 | 25 | First listing |
| 2–4 | 25 and 26 | Second listing introduces a deliberately mis-scoped placement date. A repeat and a failed check leave the conflict intact. |
| 5 | 25 | A simulated reviewer uses the preserved heading to correct scope. The original answer is still available at cutoff 2. |
| 6 | 27 | The employer edits the first listing. |
| 7 | 27 | Two independent listing versions now support the same day. |
| 8–9 | 27 | Scoped absence and reappearance change visibility. Neither implies closure. |

All nine comparisons passed. An unchanged observation created no new answer revision. A separate 30-window control distinguished 30 sightings from two sightings with 28 failed checks. Six mutations were detected individually, covering a corrupt quote offset, missing correction evidence, payload tampering, future corrections leaking backwards, missed correction invalidation and collapsed collection history.

## Extraction findings

The controls yielded 13 labelled lines, 11 typed candidates and 14,613 XMI bytes. Conditional grade alternatives stayed unresolved. Identical grade mentions under Required and Preferred retained distinct headings and paths. A literal line count and a typed candidate count measure different things. This comparison cannot establish an accuracy advantage for UIMA.

Three retained adverts were also processed through extraction only. One yielded a start month and closing day after preserving HTML br boundaries. The other two yielded no typed candidates. A synthetic break now exercises the fix. The private inputs are excluded.

## Reproduce

From docs/archive/c7 in this checkout, use Python 3.12 and an unprivileged account with PostgreSQL 16 initdb and postgres on PATH. Use a separate environment for the C1 generator. The runner creates a temporary single-user cluster and never connects to a running database.

```sh
work=$(mktemp -d)
python3.12 -m venv "$work/c1"
python3.12 -m venv "$work/c3"
export C1_PYTHON="$work/c1/bin/python"
export PATH="$work/c1/bin:$PATH"
"$C1_PYTHON" -m pip install neverblink-linkml==0.19.3 linkml==1.12.2 linkml-runtime==1.12.2 SQLAlchemy==2.1.10
"$work/c3/bin/python" -m pip install apache-hamilton==1.90.0 dkpro-cassis==0.12.0 PyYAML==6.0.5 beautifulsoup4==4.15.0
curl -fsSL https://repo.maven.apache.org/maven2/org/dkpro/core/dkpro-core-api-segmentation-asl/2.5.0/dkpro-core-api-segmentation-asl-2.5.0.jar -o "$work/segmentation.jar"
runner="$PWD/run.py"
(cd "$work" && "$work/c3/bin/python" "$runner")
```

The adapter verifies the JAR digest. Expect the controls summary, revision rows and six caught faults. An optional JSON file argument accepts an array of C2 records with id and either lists or escaped content. Only synthetic controls enter SQL.

## Limits and decisions

- The registry assumes verified job-specific routes. Learned blocking, matching, merges and splits remain separate C5 work.
- The narrow C6 projection exposes candidate days and supporting IDs. A conflict still needs review. Add a scope check before automatic publication and retain unresolved cases for agents.
- Hamilton runs extraction. SQL handles affected-route selection and replay. Reconsider additional infrastructure if scoped results diverge, recovery misses updates, or measured backfill and freshness requirements exceed this design.
- This test covers a single writer, SQL reads and canonical fixture payloads. Live acquisition, raw HTTP preservation, production MCP access, concurrent publication and retrieval quality remain untested.
