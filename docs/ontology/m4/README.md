# M4 · Shadow relational knowledge integration

22 December 2026 · Base qualified M3 commit `639543ba2c65c51211b879f3ac7e13688f793d42`.
Implementation and evaluation harness, **not live accuracy qualification**.
No production connections, deployments, owner writes, external model calls or
spend. Existing source-scoped posting IDs and Workday cross-listing view remain
intact.

## Model and execution

The existing Hamilton lifecycle and PostgreSQL artifact publisher now expose
small overridable invocation/publication hooks. M3 continues to use the same
code, grants and canonical JSON. M4 declares ordinary Python dataflow functions
in `jobwatch.resolution.nodes`:

```mermaid
flowchart TD
  A[Query version and frozen population] --> B[candidate_set]
  L[Left public version + selected M3 timing artifact] --> D[deterministic_assessment]
  R[Right public version + selected M3 timing artifact] --> D
  L --> Q[jev_question]
  R --> Q
  Q --> F[Explicit bounded Jev call / retained receipt]
  D --> H[hybrid_assessment]
  Q --> H
  F --> H
  H --> G[reconciliation over explicitly chosen assessments]
  D --> G
```

The evaluation freezes candidate pairs once. They are not a computational input
to the individual pair verdict: the *versions and evidence* are. A new
candidate population invalidates candidate generation, not old comparisons.
The two versions are canonicalised before any matching. An explicitly selected
M3 timing result is a real upstream artifact reference; a changed timing
interpretation invalidates affected comparisons without changing the employer
document. No latest-artifact heuristic is used. Changing only the model
response or decision threshold changes the hybrid invocation only; the
deterministic result is reused. Model calls occur outside DB transactions;
the returned receipt is an explicit Hamilton input, not a hidden side effect.
The source-code refactor conservatively changes M3's code revision once, so
existing M3 artifacts are retained but new calls might recompute them.

The first bounded classical union uses normalized title/location trigrams,
normalized BM25, scoped provider keys, exact advert URL, known specific
application URLs, substantial-description fingerprints and Workday's existing
cross-site key. No mandatory employer filter, location equality or global time
cutoff. Per-route top 3 with ties and total cap 30, retaining all excluded
retrieved pairs and the whole population. Scope cap 5,000 records (fail closed,
do not silently truncate); exact reference scorer on a frozen PostgreSQL
snapshot, not a production indexed search. Reuse existing public version
columns and URL identity. This is a C5-inspired implementation, not a claim
that its BM25 scores or recall reproduce the earlier FTS-based experiment.
Next optimise indexed retrieval against this reference when measured; vector
or learned blocker remains optional.

The pair decision questions are distinct: same opportunity, same programme,
same specific application destination. Deterministic rules abstain on weak
evidence, common title, generic destinations, location differences, and
programme labels. Even scoped native keys may be reused; the opportunity rule
needs a scoped key or known specific route and consistent company, title,
location and substantial text. Explicit start-year conflicts veto a positive
opportunity match, not evidence of a different employer. Only explicit
application URLs on recognised specific ATS routes participate in application
route equality; do not infer them from a general advert URL. Truncated text
cannot establish an exact fingerprint. No specific application route available
is unresolved, not different.

Jev gets allowlisted public fields and two separately fixed questions
(supported same, supported different). The current HTTPX adapter uses the
previous experiment's Jev-compatible `/v1/systemone` noul protocol, pinned to
an explicitly requested model; the live API has not been exercised. No automatic
retries or redirects. The service's score is not a calibrated probability.
Provisional boundaries >=0.90 and opposing <=0.10; independent rule veto.
No paid request if the deterministic arm was decisive. For ambiguous pairs
both arms still return a row; missing model answers, failures, disagreement or
budget exhaustion remain visible, never invented negative labels.
Reference labels, owner records, internal IDs and blocking scores are not
included in the model request.

Reconciliation considers an explicitly selected set of pair artifact IDs,
never "latest wins". Positive paths propose a group, but each pair must
independently support it: absent or unresolved edges leave it under review;
negative edges mark a dispute. All group outputs are shadow, not materialised
authoritative recruitment entities. Duplicate, conflicting assessment
versions require an explicit choice; historical assessments remain intact.
This is an intentionally small first reconciliation policy, not a global
clustering system or an assertion supersession engine.

## Ossie v0.4 and migration 0019

The domain version is v0.4; the Ossie specification version remains the pinned
`0.3.0.dev0`. All existing 32 entities and their existing required fields
are retained. Extend AnalysisArtifact with optional comparison_version and
multivalued population; extend AnalysisFailure with optional comparison_version.
Generation emits the corresponding fields/FKs and population association.
Physical mappings: existing listing_version UUID is the query/focus, pair
comparison_version is a canonical second UUID with a strict order check.
The population association contains other considered listing versions (including
nonretrieved and budget-excluded), or additional subjects used in reconciliation.
Check exact edge set, manifest, output digest, pair scope and population on
cache read; actual SQL FK-backed edges link to both M3 artifacts and the selected
pair assessments. No second store. Only local owner/collector SELECT and
collector INSERT on the new relation; no new owner/remote authority.
No new IdentityClaim or Opportunity rows are created by this experiment.

## Python API

Use only a qualified disposable or restored development snapshot. On a
collector object explicitly configured for that database:

```python
from jobwatch.resolution.postgres import generate_candidates, assess_pair, reconcile
result, executions = generate_candidates(collector, query_version, population_versions)
result, executions = assess_pair(collector, a, b, 'opportunity', timing_artifacts={
    str(a): timing_artifact_a, str(b): timing_artifact_b,
})
```

Candidate population can be supplied explicitly or selected from all current
posting versions in one read-only repeatable-read transaction, regardless
of screen/status. This is an explicit snapshot of current pointers, not an
as-of world reconstruction. Historical pairs can be passed explicitly.
Legacy versions honestly retain their original recorded evidence digest;
no fabricated M2 capture or document. Pair comparisons use a selected timing
artifact only when explicitly supplied, and verify side and output digest.
A second run can use the durable exact invocation. Reconciliation takes
a query version, selected pair artifact IDs and relation.

## Experiment: same candidate pairs, independent labels

See the [experiment preparation report](experiment-preparation.md) for dataset coverage, label readiness and the holdout protocol.

1. Use `docs/archive/c5/dataset/recruitment.py` and its earlier review queue as a
   sampling starting point, not as labels. The existing 298 title/location
   change reviews and 17 same-tenant cross-board candidates are not a verified
   cross-provider benchmark. Dense keys in earlier snapshot are not UUIDs.
   Work from one private **new consistent development snapshot**, using retained
   evidence, explicit UUIDs and a pinned employer/date holdout.
2. Export records using `load_records(conn, version_ids, timing_artifacts=...)`
   in one read-only repeatable-read transaction on the approved development
   snapshot. Export only the returned allowlisted public-version dictionaries
   to private records.json. Obtain additional reference pairs *independently*
   of the blocking union (cross-source duplicates, same-title negatives,
   recurring intakes, location differences, route changes and ambiguous
   reposts). Enumerate positives within a defined adjudicated query scope
   for candidate-recall evaluation. Keep independent same/different/unresolved
   labels per relation with supporting version/path locators and adjudicator
   notes; hide matcher and retrieval scores from reviewers. Keep all
   advert text, labels, private receipts and identifiers outside Git.
3. Freeze the query IDs and candidate sets without looking at labels.
4. Compare rules and the gated Jev augmentation on exactly the same unordered
   pair/relation list. Report candidate recall independently, accepted-match
   precision, false positives, recall within candidate pairs, end-to-end
   recall on independently enumerated positives, abstention, missing model
   results, identical pair digest, token usage, cost and latency. Unknown
   references are not negatives. If positive enumeration is incomplete, recall
   is only on the reference positives, not full-corpus recall. Do not claim
   calibrated probabilities or production thresholds from this first run.
5. Repeat at least three fresh Jev replicates (same frozen pairs, explicit
   replicate IDs). Report per-relation and employer grouping, especially
   false accepted identities; keep test employers/later cycles held out.
   Do not select thresholds using held-out labels. Compare on actual
   independently adjudicated pairs; no synthetic scores as accuracy evidence.

Private `queries.json`: array of version UUIDs. Private `labels.json`:
array of objects with left, right, relation, label ('same', 'different',
'unresolved'), with review evidence metadata. The label file is used only
for metrics, never passed to a scorer.

```sh
python -m pip install -e '.[analysis,acquisition,chat-mcp]'
python docs/ontology/m4/experiment.py --records "$PRIVATE/records.json" \
  --queries "$PRIVATE/queries.json" --relations opportunity programme application_route \
  --freeze "$PRIVATE/frozen.json"
python docs/ontology/m4/experiment.py --records "$PRIVATE/records.json" \
  --freeze "$PRIVATE/frozen.json" --labels "$PRIVATE/labels.json" \
  --output "$PRIVATE/rules-only.json"
```

The offline run marks all genuinely ambiguous model calls not_run; its
hybrid metric row is **not** a valid Jev comparison. It returns
all_required_model_responses_available=false when applicable. After explicit
approval for public inputs, a *separate* inference budget and a supported
pinned model, use the same command with `--live --approved-public-inputs
--model "$JEV_REVISION" --replicate 1 --max-calls "$APPROVED_CALLS"
--usd-limit "$APPROVED_USD" --usd-per-million "$CURRENT_PRICE"
--receipt-ledger "$PRIVATE/jev-rep1.jsonl"` and a new output file. Configure
TYPESAFE_API_KEY outside Git and provider-side spending controls. The local
estimate (UTF-8 byte upper approximation and reported cost where available)
is not a binding billing guarantee; pre-dispatch reservations and completed
receipts are fsync'd to an exclusive private ledger. No newly authorised
spend follows from M4 implementation. Replay using `--replay-ledger` with
the original model and replicate; no network and unmatched receipts stay
not_run. Do not retry unknown reservations automatically.

## Qualification

See the [independent PostgreSQL 17 qualification](qualification-pg17.md) for the complete repository-side results. The initial implementation rehearsal is summarised below.

- 99 available offline tests passed (87 prior tests plus 12 M4 controls using
  actual Hamilton, mock Jev HTTPX, exact freeze digests and failure/abstention).
  The local checkout is partial, not the full 394-test M3 repository.
- Ossie -> LinkML -> SQL generation passed using the original pinned schema
  and generators; 389 recommended-slot and one no-tree-root lint warnings, no
  importer warnings/errors. No additional entity types.
- Disposable PostgreSQL 16 partial rehearsal applied 17 of 19 migrations
  (0004 and 0014 omitted because the local engine is not PG17/vector0.8.7).
  Populated M1/M2/M3 upgrade, actual collector writes and twelve rejection
  checks passed. Full PG17 rehearsal remains required.
- Four new DB integration tests cover whole population scope, pair reuse,
  real hybrid and reconciliation artifact publication, both M3 timing edges
  and grants. They require the repository-side disposable PG17 harness and
  were not executed locally.
- No real Jev calls or independently labelled recruitment comparison was run.
  This is implementation of the comparison, not evidence for model lift.

```sh
python -m unittest discover -s tests -v
PYTHON="$(command -v python)" scripts/test_postgres.sh
docker run --pull never --rm --network none --user postgres \
  --mount "type=bind,src=$PWD,dst=/repo,readonly" --entrypoint python3 \
  jobwatch-postgres-vector:17.11-0.8.7 \
  /repo/docs/ontology/m4/validate_sql.py --pg-bin /usr/lib/postgresql/17/bin
```

Check all four M4 integration tests actually execute. Run the pinned-schema
generator via `validate_ontology.py --ossie-schema PATH`. Report results on
a separate qualification branch, no automatic merge or deployment.
