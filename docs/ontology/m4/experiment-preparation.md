# M4 recruitment-pair experiment preparation

22 December 2026 · Offline preparation · No Jev requests or inference costs

## Coverage and label readiness

| Available evidence | Coverage | Label limitation |
| --- | --- | --- |
| C5 version-history audit | 10,969 versions over 4,309 histories and 6,660 adjacent transitions | Same provider key or matching description does not establish the same opportunity. |
| C5 continuity queue | 298 title or location changes across 266 keys. Employer-grouped folds contain 71, 56, 57, 57 and 57 changes. | A review queue biased toward changes in a single listing history. Its dense keys are local to the snapshot, and its folds have no validated M4 temporal cutoff. |
| C5 near-other-key queue | 295 review rows, potentially involving repeated pairs | Lexically selected proposals. Different listing keys do not establish a negative example. |
| C5 cross-board queue | 17 candidates from four Lloyds Workday boards | One employer and one ATS. Requisition stems and matching titles do not establish cross-provider coverage or identity. |

The [C5 audit](../../archive/c5/dataset/README.md) provides aggregate counts and
sampling methods. This workspace supplied no compatible development snapshot,
UUID-level cohort manifest, or independently adjudicated M4 label file. Zero
adjudicated recruitment pairs were available to this qualification. Coverage
by relation, employer group, period, or provider for a real M4 test set is
therefore unmeasured. The earlier continuity pilot and the WDC product
benchmark cannot supply recruitment identity labels.

## Cohort and holdout manifest

Build from one approved, consistent development restore. In one read-only,
repeatable-read transaction, select immutable version UUIDs and export their
allowlisted public evidence with `load_records`. Keep a separate private
manifest recording snapshot identity and as-of time, canonical employer group
(including aliases), provider, listing history, version UUID, recorded time,
and any explicitly selected M3 timing artifact. Note missing evidence and
route availability. Use recorded time consistently for splitting. Log known
recruitment cycles separately, with their evidence.

Choose and lock the later-period cutoff and held-out employer groups before
scoring or viewing review outcomes. The development pool contains only early
records from development employers. Reserve all records from held-out
employers and all records at or after the time cutoff for evaluation. Keep
earlier versions of histories that cross the cutoff out of development and
retain them as evaluation context if needed. Check for employer aliases,
shared version UUIDs, listing histories and duplicate unordered pairs across
splits. Reject tuning labels touching a held-out employer, a later-period
record, or an evaluation history. Keep cross-split pairs out of tuning. For
reporting, distinguish employer-only, later-period-only, and intersecting
holdouts. An earlier context record does not make a query a later-period query.

Keep separate development and evaluation freezes. In each, document the
population and query selection before opening labels. The current harness
caps candidates' source population at 5,000 other records per query. If the
eligible scope exceeds the cap, preregister bounded scopes and report the
scope exclusions and their impact on recall. Preserve the original reference
positives that are in the evaluated population even if the blocker misses them.

## Independent pair review and baseline

1. Use the C5 queues to seed sampling strata. Rebuild examples against the
   new snapshot's UUIDs and evidence. Add independent searches for cross-source
   duplicates, common-title different opportunities, recurring intakes,
   location variants, route changes, and ambiguous reposts. For designated
   query scopes, enumerate positives independently of the candidate union and
   record whether each scope was exhaustively adjudicated.
2. Freeze query IDs and candidates separately from reference labels. Give
   reviewers two versioned evidence records and a relation to adjudicate.
   Withhold matcher output, candidate score, model scores and the candidate
   versus independently sampled origin. Take separate reviews and reconcile
   disagreements against evidence, preserving unresolved cases.
3. Store the canonical unordered version pair and relation (`opportunity`,
   `programme`, or `application_route`) with one final `same`,
   `different` or `unresolved` label per relation. Keep reviewer decisions,
   evidence version/path locators, disagreement rationale, and adjudication
   notes as private metadata. Missing or generic routes and unsupported
   lifecycle differences can remain unresolved.
4. Run the frozen-pair harness offline first. Retain the freeze, pair and
   reference digests. Report version, query and pair counts, labelled and
   unresolved counts, relation and provider combinations, employer and time
   strata, candidate hits versus independently enumerated positives, and
   evidence/route omissions. Report recall on reference positives only where
   exhaustive review could not be established. Keep records, identifiers,
   notes and score outputs outside Git.

```sh
umask 077
python docs/ontology/m4/experiment.py --records "$PRIVATE/records.json" \
  --queries "$PRIVATE/queries.json" --relations opportunity programme application_route \
  --freeze "$PRIVATE/frozen.json"
python docs/ontology/m4/experiment.py --records "$PRIVATE/records.json" \
  --freeze "$PRIVATE/frozen.json" --labels "$PRIVATE/labels.json" \
  --output "$PRIVATE/rules-only.json"
```

Both commands were exercised on a three-record synthetic control. It froze
three pair/relation rows, retained one intentionally missed reference
positive in the recall denominator, and reported all three model answers as
`not_run`. The control tests file compatibility and accounting only.

A paid comparison is pending a populated, independently reviewed freeze and
an explicit model and budget approval. Use the same freeze for rules and
each Jev replicate. Keep the held-out labels out of threshold selection.
