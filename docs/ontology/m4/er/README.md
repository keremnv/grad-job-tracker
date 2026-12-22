# M4 recruitment entity-resolution experiment: readiness

22 December 2026 · Base `8495bd0` · Branch `exp/m4-entity-resolution` · No inference, no production access

**Status: the tooling is ready. The dataset is not.** The only snapshot available offline ends on 27 October 2026. It
gives 120 of about 200 pairs, no same-employer cross-source duplicates and no usable development split. The numbers below
are a rehearsal of the pipeline, not experiment results. A December backup is needed before pairs are frozen for real.

## Pipeline

| File | Role |
| --- | --- |
| [restore.sh](restore.sh) | Verified backup into a disposable container without networking. Owner tables stay empty |
| [dataset.py](dataset.py) | C5 queues (pinned builder, unchanged), further strata, holdouts, records, automatic labels |
| [labels.py](labels.py) | Label rules over source evidence. Does not read any matcher, blocker or model output |
| [recall.py](recall.py) | Reference positives found without the blocker, recall, and a probe of unretrieved pairs |
| [adjudicate.py](adjudicate.py) | Blind packets for adjudication and audit, and two-reviewer merging. Never calls a model |
| [arms.py](arms.py) | Frozen pairs, four arms, tuning, metrics, cost estimate. Reuses the M4 matcher, runtime, metrics and Jev client |

```sh
umask 077; export PYTHONPATH=src:docs/ontology/m4/er; E=docs/ontology/m4/er
bash $E/restore.sh BACKUP.dump SHA256 "$PRIVATE/sock" m4-er      # socket path must stay under 107 bytes
python $E/dataset.py --socket "$PRIVATE/sock" --out "$PRIVATE/v1" --snapshot LABEL --cutoff 2026-12-01T00:00:00+00:00
python $E/recall.py --socket "$PRIVATE/sock" --data "$PRIVATE/v1"
python $E/adjudicate.py --socket "$PRIVATE/sock" --data "$PRIVATE/v1"
python $E/arms.py freeze --data "$PRIVATE/v1"
python $E/arms.py estimate --data "$PRIVATE/v1"
python $E/arms.py run --data "$PRIVATE/v1" --out "$PRIVATE/v1/offline.json"
```

## 1. Coverage (October rehearsal)

636 listings, 1,633 versions, 9 employers, 10 days, three providers. Frame is every eligible pair before sampling.

| Stratum | Frame | Quota | Drawn, with backfill |
| --- | ---: | ---: | ---: |
| C5 title or location change | 1 | 40 | 1 |
| C5 near other key | 1 | 20 | 1 |
| Text-only edit | 6 | backfill | 6 |
| Cross-source or cross-employer, same or similar title | 2 | 30 | 2 (both cross-employer) |
| Recurring intake | 16 | 25 | 16 |
| Ambiguous repost | 5 | 20 | 2 |
| Shared native job | 26 | 15 | 12 |
| Similar but distinct wording | 2,894 | 20 | 50 |
| Location variant | 342 | 10 | 10 |
| Independent uniform draw | 2,813 | 10 | 10 |
| Unchanged control | 990 | 10 | 10 |
| **Total** | | **200** | **120** |

The C5 queues counted 298 changes, 295 near-key rows and 17 Lloyds pairs in the December data. They exist only there,
with snapshot-local keys, so they must be rebuilt. Two employers supply 74 of the 120 pairs.

**Holdouts.** Employers are held out by hash, up to 40% of listings, before scoring. Versions recorded at or after the
cutoff are held out too. Earlier versions of a history that crosses the cutoff are kept out of development. In October
every listing was re-observed on the last day, so one pair is left for development. The temporal holdout cannot be
tested on this snapshot.

## 2. Automatic labels

A label needs two agreeing pieces of evidence, and one must be a provider field that no arm receives (`hidden`), unless
the adverts themselves contradict each other (`stated`).

| Rule | Label | Rehearsal |
| --- | --- | ---: |
| Same key, unchanged provider creation time, same title | same | 5 |
| Same requisition and internal job, same title, year and places | same | 1 |
| Titles state disjoint start years | different | 16 |
| Listed together, disjoint role words, different unit | different | 6 |
| Listed together, different level, plus different requisition, unit or contract | different | 2 |
| Differently named employers | different | 2 |
| **Automatic total** | | **32 of 120 (27%)** |
| Unresolved | | 88 |

- **Shared identifiers do not establish identity.** 26 current pairs share a Greenhouse internal job or requisition.
  Many are plainly different roles, such as a graduate and a PhD post. Only one met the `same` rule.
- **Unresolved:** 53 insufficient evidence, 13 shared requisition with different wording, 12 same key without a
  comparable creation record, 10 location variants.
- **Evidence tiers:** 24 `different` labels have stated and hidden evidence, 2 have stated only. All 6 `same` labels
  have hidden evidence.
- **Audit: not done.** The implementing agent read the automatic labels of the first draw against their evidence and
  found no error. That reading was not blind or independent. A blind audit sample of up to 8 per rule (24 here) is
  mixed into the adjudication packet.
- **Circularity.** Arm B and the intake rule both read years in titles, so B is favoured on those pairs. Metrics are
  reported by evidence basis. The main comparison should use adjudicated pairs.

**Remaining adjudication here:** 88 pairs, 24 audit items and 21 probe items, 133 in total. Two independent reviewers
each quote both adverts verbatim. Disagreement or a missing quote leaves the pair unresolved. Reviewers do not see the
stratum, rule, listing key or any score. Jev must not be a reviewer.

## 3. Candidate recall

Positives come from native identifiers and creation times, without using the blocker.

| Reference positives | Found | With identifiers and URLs | Text only |
| --- | ---: | ---: | ---: |
| Unchanged history | 355 | 52 of 52 sampled | 52 of 52 |
| Edited history | 12, on 2 listings | 2 of 2 | 2 of 2 |
| Two listings, one requisition | 1 | 1 of 1 | 1 of 1 |
| Cross-board | 0 | not measurable | not measurable |

These are easy positives and **say little about recall on hard duplicates**. Mean volume is 5.6 candidates per query. The
probe draws one unretrieved same-employer pair and one other pair for each of 40 random queries. 59 of 80 were
labelled different automatically and 21 need adjudication.

## 4. Proposed arms

| Arm | Configuration |
| --- | --- |
| A | `c5-shadow-v1`, unchanged |
| B | Title trigram Jaccard 0.4, description 3-gram Dice 0.4, place Jaccard 0.2. Same at 0.90 or above, different at 0.45 or below. A different employer or disjoint title years gives different |
| C | `typesafe/jev-1.16-20261216`, the M4 opportunity questions. Same or different at 0.90 or above with the opposite score at 0.10 or below. No veto |
| D | A, then the same Jev answer where A is unresolved, with the M4 start-year veto |

B is tuned by grid search once development has 15 labels of each class, otherwise the defaults above apply. The code
rejects tuning labels from any other split. Utility is +1 for correct, −4 for a false same, −2 for a false different.

**C and D are close to the same arm.** The opportunity rule in A never returns different, and returns same only when
every field matches. It decided 10 of 120 pairs, all unchanged controls. D can differ from C only on such pairs or
through the veto. Expect D to show a small saving in calls, not an accuracy gain, unless A gains more rules.

Only the `opportunity` relation is prepared. Application-route equality is an exact URL rule, and no programme
labels exist.

Application URLs come from the `applyUrl` field of Lever and Ashby, because no current code fills the M1 table. Timing
artifacts use the M3 dataflow and exist only for Greenhouse.

## 5. Inference estimate, three replicates

| | Calls | Expected | Cautious | Client reservation |
| --- | ---: | ---: | ---: | ---: |
| Rehearsal, 120 pairs, C | 360 | $0.04 | $0.05 | $0.17 |
| Rehearsal, D alone | 330 | $0.04 | $0.05 | $0.15 |
| **200 pairs, C and D sharing answers** | **600** | **$0.07** | **$0.09** | **$0.28** |

The price of $0.021 per million input tokens was measured in the D1 pilot. Tokens are estimated as bytes divided by 4
(expected) or 3 (cautious), at a mean of 21 kB per request. The last row scales that mean, so re-estimate on the real
freeze. The client reserves one token per byte and stops at its cap, so the cap must exceed the reservation: propose
600 calls and $0.40. Sharing one answer between C and D also stops model noise from appearing as a difference.

## Needed next

1. A December backup, then rebuild and lock pairs, holdouts and labels.
2. A decision on location variants: one opportunity or several. The ontology allows several openings per opportunity
   but does not settle this. They stay unresolved until decided.
3. Approval of two adjudicator models and a budget.
4. Approval of the Jev model, call cap and spending cap.

Offline tests: 420 pass (406 existing, 14 new in `tests/test_m4_er.py`). PostgreSQL integration tests were not rerun,
because no code under `src` changed.
