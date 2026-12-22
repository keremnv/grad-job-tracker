# M4 recruitment entity-resolution experiment: readiness

22 December 2026 · Base `8495bd0` · Branch `exp/m4-entity-resolution` · No inference, no production access

**Status: finished. The results are in [RESULTS.md](RESULTS.md).** This page is the readiness report from before adjudication and
inference. Two things changed afterwards: one reviewer (Claude Opus 5.6) was used instead of two, and location variants were
decided. A first rehearsal on an October snapshot (commit `28dde02`) is superseded.

## Pipeline

| File | Role |
| --- | --- |
| [restore.sh](restore.sh) | Verified backup into a disposable container without networking. Owner tables stay empty |
| [dataset.py](dataset.py) | C5 queues (pinned builder, unchanged), further strata, holdouts, records, automatic labels |
| [labels.py](labels.py) | Label rules over source evidence. Does not read any matcher, blocker or model output |
| [recall.py](recall.py) | Reference positives found without the blocker, recall, and a probe of unretrieved pairs |
| [adjudicate.py](adjudicate.py) | Blind packets for adjudication and audit, and merging of finished reviews. Never calls a model |
| [arms.py](arms.py) | Frozen pairs, four arms, tuning, metrics, cost estimate. Reuses the M4 matcher, runtime, metrics and Jev client |
| [results.py](results.py) | Aggregate results over the replicates |

```sh
umask 077; export PYTHONPATH=src:docs/ontology/m4/er; E=docs/ontology/m4/er
bash $E/restore.sh BACKUP.dump SHA256 "$PRIVATE/sock" m4-er      # socket path must stay under 107 bytes
python $E/dataset.py --socket "$PRIVATE/sock" --out "$PRIVATE/v1" --snapshot LABEL --cutoff 2026-12-08T00:00:00+00:00 --agencies grayce 'a team'
python $E/recall.py --socket "$PRIVATE/sock" --data "$PRIVATE/v1"
python $E/adjudicate.py --socket "$PRIVATE/sock" --data "$PRIVATE/v1"
python $E/arms.py freeze --data "$PRIVATE/v1"
python $E/arms.py estimate --data "$PRIVATE/v1"
python $E/arms.py run --data "$PRIVATE/v1" --out "$PRIVATE/v1/offline.json"
```

## 1. Coverage

11,070 versions, 4,328 listings, 57 employers, five providers. The 200 pairs touch 29 employers. Frame is every eligible pair
before sampling, and strata overlap there.

| Stratum | Frame | Drawn | Same | Different | Unresolved |
| --- | ---: | ---: | ---: | ---: | ---: |
| C5 title or location change | 309 | 40 | 19 | 0 | 21 |
| C5 near other key | 306 | 20 | 0 | 1 | 19 |
| Cross-board, one employer | 35 | 20 | 10 | 0 | 10 |
| Same title, different employers | 999 | 8 | 0 | 8 | 0 |
| Recurring intake | 16 | 16 | 0 | 16 | 0 |
| Ambiguous repost | 391 | 20 | 1 | 0 | 19 |
| Shared native job | 491 | 15 | 2 | 0 | 13 |
| Similar but distinct wording | 11,722 | 20 | 0 | 0 | 20 |
| Location variant | 1,347 | 10 | 0 | 0 | 10 |
| Independent uniform draw | 12,669 | 15 | 0 | 7 | 8 |
| Unchanged control | 5,809 | 10 | 8 | 0 | 2 |
| Text-only edit (backfill) | 618 | 6 | 6 | 0 | 0 |
| **Total** | | **200** | **46** | **32** | **122** |

The independent draw takes up to 400 uniform pairs per employer without looking at titles, text or identifiers.

Limits of this sample:

- **No cross-provider duplicates.** Every cross-board pair is Lloyds on Workday. No employer in the data uses two providers.
- **Recurring intakes are one employer** (Cambridge Consultants), and all 16 available pairs are used.
- Stripe supplies 41 pairs, Lloyds 23, Cambridge Consultants 20. Report results by employer as well as overall.

**Holdouts.** 21 employers (40% of listings) are held out by hash. The time cutoff is 8 December, chosen from weekly
record counts before looking at pairs. Earlier versions of a listing that crosses the cutoff are kept out of development.

| Split | Pairs | Same | Different | Unresolved |
| --- | ---: | ---: | ---: | ---: |
| Development | 55 | 17 | 4 | 34 |
| Held-out employer | 29 | 4 | 16 | 9 |
| Later period | 44 | 11 | 4 | 29 |
| Both | 62 | 9 | 8 | 45 |
| Evaluation context | 10 | 5 | 0 | 5 |

Sampling and label rules were revised twice on this snapshot before the final freeze, after reading labels from all
splits. No matcher setting was changed. The changes are listed under section 2.

## 2. Automatic labels

A label needs two agreeing pieces of evidence, and one must be a provider field that no arm receives (`hidden`), unless
the adverts themselves contradict each other (`stated`).

| Rule | Label | Pairs |
| --- | --- | ---: |
| Same key, unchanged creation time, same title, a place in common | same | 28 |
| Same requisition, title, year and places, plus same internal job or another Workday board | same | 13 |
| Same key, creation time and job, one title contains the other | same | 5 |
| Titles state disjoint start years | different | 16 |
| Differently named employers | different | 8 |
| Listed together, disjoint role words, different unit | different | 6 |
| Listed together, different level, plus different requisition, unit or contract | different | 2 |
| **Automatic total** | | **78 of 200 (39%)** |

Unresolved: 62 insufficient evidence, 15 same key with changed role wording, 14 same advert under a separate record,
12 location variants, 11 shared requisition with different wording, 5 same key without a comparable creation record,
3 same key moved to a different place.

- **Evidence quality.** All 46 `same` labels have hidden evidence. Of 32 `different` labels, 24 have stated and hidden
  evidence and 8 have stated only.
- **Identifiers mislead in both directions.** One employer writes the literal requisition "See Opening ID" on 971 listings.
  Values on more than 10 listings of a board are now discarded. Other employers attach different roles to one internal job.
- **Relocation.** An unchanged creation record no longer gives `same` when the two versions share no place.
- **Audit: not done.** The implementing agent read the labels against their evidence, which led to the relocation rule. That was
  not blind or independent. 45 automatic labels, up to 8 per rule, are mixed blind into the adjudication packet.
- **Circularity.** Arm B and the intake rule both read years in titles, and both look at titles and places. B is favoured on
  automatic labels. The main comparison should use adjudicated pairs, and metrics are split by evidence basis.

**Remaining adjudication:** 122 pairs, 45 audit items and 16 probe items, 183 in total. Two independent reviewers each
quote both adverts verbatim. Disagreement or a missing quote leaves the pair unresolved. Reviewers do not see the stratum,
rule, listing key or any score. Jev must not be a reviewer.

## 3. Candidate recall

Positives come from native identifiers and creation times, without using the blocker. Population is all 4,328 current listings.

| Reference positives | Found | With identifiers and URLs | Text only |
| --- | ---: | ---: | ---: |
| Unchanged history | 4,527 | 45 of 45 sampled | 45 of 45 |
| Edited history | 1,105 | 45 of 45 | 45 of 45 |
| Retitled history | 69 | 37 of 37 listings | 37 of 37 |
| Two listings, one requisition | 41 | 41 of 41 | 41 of 41 |
| Cross-board | 17 | 17 of 17 | 17 of 17 |

All 185 sampled positives are retrieved, at a mean of 6.0 candidates per query. **Read this as an upper bound.** The label
rules only accept positives whose titles match or contain each other, so heavily reworded duplicates are not in the
reference. The probe covers that gap: for 40 random queries it draws one unretrieved same-employer pair and one other
pair. 64 of 80 are different by rule and 16 need adjudication.

## 4. Proposed arms

| Arm | Configuration |
| --- | --- |
| A | `c5-shadow-v1`, unchanged |
| B | Title trigram Jaccard 0.4, description 3-gram Dice 0.4, place Jaccard 0.2. Same at 0.90 or above, different at 0.45 or below. A different employer or disjoint title years gives different |
| C | `typesafe/jev-1.16-20261216`, the M4 opportunity questions. Same or different at 0.90 or above with the opposite score at 0.10 or below. No veto |
| D | A, then the same Jev answer where A is unresolved, with the M4 start-year veto |

B is tuned by grid search once development has 15 labels of each class. It has 17 same and 4 different, so the defaults
above apply until adjudication adds more. The code rejects tuning labels from any other split. Utility is +1 for correct,
−4 for a false same, −2 for a false different.

Offline check on the 78 automatic labels. This tests the plumbing and is **not** an accuracy result, for the reason above.

| Arm | Same, correct | Different, correct | Wrong | Abstained |
| --- | ---: | ---: | ---: | ---: |
| A | 12 of 46 | 0 of 32 | 0 | 66 |
| B | 33 of 46 | 31 of 32 | 0 | 14 |

**C and D are close to the same arm.** A never returns different, and returns same only when every field matches. It decided
14 of 200 pairs. D can differ from C only there or through the veto. Expect a 7% saving in calls, not an accuracy gain,
unless A gains more rules. The informative comparison is B against C.

Only the `opportunity` relation is prepared. Application-route equality is an exact URL rule, and no programme
labels exist. Application URLs come from the `applyUrl` field of Lever and Ashby, because no current code fills the M1
table. Timing artifacts use the M3 dataflow and exist only for Greenhouse.

## 5. Inference estimate, three replicates

| | Calls | Expected | Cautious | Client reservation |
| --- | ---: | ---: | ---: | ---: |
| C, all pairs | 600 | $0.05 | $0.07 | $0.22 |
| D alone | 558 | $0.05 | $0.06 | $0.20 |
| **C and D sharing answers** | **600** | **$0.05** | **$0.07** | **$0.22** |

The price of $0.021 per million input tokens was measured in the D1 pilot. Tokens are estimated as bytes divided by 4
(expected) or 3 (cautious), at a mean of 16 kB per request. The client reserves one token per byte and stops at its cap, so
propose 200 calls and $0.10 per replicate, $0.30 in total. Sharing one answer between C and D also stops model noise from
appearing as a difference.

Adjudication is 366 calls for two reviewers, about 0.74 million input and 0.05 million output tokens each. Two reviewers at
the listed DeepSeek V4.1 Flash price ($0.15 in, $0.60 out) would cost about $0.28, more if they emit reasoning tokens.

## Needed next (as of the readiness report, all since settled)

1. A decision on location variants: one opportunity or several. The ontology allows several openings per opportunity
   but does not settle this. They stay unresolved until decided.
2. Approval of two adjudicator models and a budget, then adjudication, audit and tuning of B.
3. Approval of the Jev model, call cap and spending cap.

Offline tests: 421 pass (406 existing, 15 new in `tests/test_m4_er.py`). PostgreSQL integration tests were not rerun,
because no code under `src` changed.
