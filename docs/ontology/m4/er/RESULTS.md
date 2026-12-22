# M4 recruitment entity-resolution experiment: results

22 December 2026 · Branch `exp/m4-entity-resolution` · Dataset and method: [README.md](README.md)

**On 125 held-out pairs Jev was right on 83–84%, against 59% for weighted similarity and 4% for the strict rules. It never
merged two different opportunities.** Its main weakness is one role advertised in several cities. The labels come from one
reviewer, so treat these figures as strong evidence, not a final accuracy.

## Held-out results

50 same, 75 different. Jev figures are the range over three replicates.

| Arm | Same found | Wrongly merged | Different found | Wrongly separated | Undecided | Correct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A strict rules | 5 | 0 | 0 | 0 | 120 | 4% |
| B weighted similarity | 18 | 4 | 56 | 5 | 42 | 59% |
| C Jev on all pairs | 30–31 | 0 | 73–74 | 2 | 18–19 | 83–84% |
| D rules, then Jev | 30–31 | 0 | 73–74 | 2 | 18–19 | 83–84% |

| Share correct, held-out subset | Pairs | B | C |
| --- | ---: | ---: | ---: |
| Unseen employers, earlier period | 29 | 72% | 86–90% |
| Known employers, later period | 40 | 58% | 83% |
| Unseen employers, later period | 56 | 54% | 82% |
| Reviewed labels only | 73 | 49% | 77–78% |
| Automatic labels only | 52 | 73% | 92% |
| Without pairs that depend on the location decision | 116 | 64% | 89–90% |

- **B against C.** Jev alone was right on 38–39 pairs and B alone on 8 (exact McNemar p < 0.0001). Pairs from one employer are not
  independent, so the p-value is optimistic. With the untuned B settings the result is the same: 58%, 3 wrong merges.
- **D adds nothing over C.** The two gave identical verdicts on all 600 answers. D saves about 7% of calls.
- **Zero wrong merges in 75** still allows a true rate of up to about 4% (95% bound).
- **Stability.** 196 of 200 pairs got the same verdict in all three replicates. None flipped between same and different.
- **Ranking.** AUC on held-out pairs: Jev's "same" score 0.995, B's score 0.815. Jev orders pairs better than its fixed thresholds
  show. This was not a planned measure.
- **Cost.** 600 calls, no failures, 2.68 million input tokens, $0.056 reported by the provider against a $0.30 cap.

## Where Jev fails

- **One role, several cities.** Of the 9 held-out pairs labelled same under the location decision, Jev found 1, called 2 different
  and left 6 undecided. Those 2 are its only held-out errors. The frozen question never says how to treat location.
- **Reposts under a new record** and heavily rewritten adverts are often left undecided.
- **Over-confidence.** On the 13 pairs the reviewer could not decide, Jev still decided 7.

## How the labels were completed

- **Location decision** (delegated by the owner). Cities are openings of one opportunity when duties, team, level and requirements
  agree. A city with its own closing date is a separate intake. The ontology says several openings can belong to one opportunity.
- **Review.** Claude Opus 5.6 reviewed all 183 packet items: 109 of the 122 open pairs were decided, 13 stay unresolved.
- **Final labels:** 85 same, 102 different, 13 unresolved.
- **Audit.** 44 of 45 automatic labels confirmed, one judged undecidable, none contradicted.
- **Missed candidates.** All 16 open probe items are different, so none of the 80 probed unretrieved pairs was a missed match.
- **Order.** Labels, location rule and B settings were committed in `4da9b79` before the first Jev call
  ([preregistration.json](preregistration.json)).

## Limits

- **One reviewer, not two.** The reviewer is a language model that also built this experiment and set the location rule. Stratum, rule
  and scores were hidden, but it had read an earlier draft of the automatic labels. There is no agreement figure.
- **Reading method.** The reviewer read titles, places, provider fields and the passages that differ, usually shortened, and not every
  advert in full. Quotes were located by script and are mostly titles, so they show what was compared, not the full reasoning.
- **Wider information.** The reviewer saw provider fields that Jev and B did not. Some reposts may be undecidable from the text alone.
- **Tuning data.** 10 of B's 26 "different" development labels are Lloyds city intakes.
- **Sample.** Strata are deliberately hard and not in natural proportion, so these are not production rates. Stripe has 36 of the 125
  held-out pairs. There are no cross-provider duplicates, and recurring intakes come from one employer.

## Recommendation

1. Use Jev in place of weighted similarity for shadow proposals. Do not merge records automatically yet.
2. State the location rule in the question, then test on **new** pairs. This set can no longer test that change.
3. Have a person check about 30 reviewed pairs, starting with the location and repost pairs, before relying on the exact figures.

Reproduce with `adjudicate.py --merge`, `arms.py tune`, `arms.py run --replay LEDGER` and `results.py`, using the private data.
