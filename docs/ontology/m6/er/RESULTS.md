# M6g entity resolution: results

26 December 2026 · Branch `exp/m6g-er-evaluation` from `8b40136` · Method and commands: [README.md](README.md) · All figures: [results.json](results.json)

**Do not spend more on Jev yet. Fix evidence and candidate search first.** Four findings support this:

1. **Requiring the same employer name loses 41% of true cross-provider counterparts.** A small word index over employer, title and
   place keeps 98% within 20 candidates.
2. **Names cannot establish employer identity.** Similar names in the company registers mostly belong to sister
   companies in one group.
3. **Comparing years misses intakes.** Spring and summer of one year look the same to the M4 rule. A cycle parser separates them.
4. **M4 compared Jev with a weak baseline.** Under its fixed policy, its accuracy lead over a one-line title rule is zero. Its real advantage is that it made
   no false merges, where the title rule made 17.

Offline work only: no live request, no model call, no canonical change. Brackets are 95% intervals from resampling whole employers.

## 1. Audit of the M4 Jev evaluation

**It reproduces.** Replaying the three saved ledgers gives an identical `results.json`. The conclusions need changing, though.

M4 held-out pairs: 50 same, 75 different, 21 employers.

| Method | Same found | False merges | Different found | False splits | Undecided | Correct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| M4 weighted similarity | 18 | 4 | 56 | 5 | 42 | 59% [48–73] |
| Title rule: one title's role words contain the other's, no year conflict | 46 | 17 | 58 | 4 | 0 | 83% [72–93] |
| Logistic model, trained on provider evidence | 47 | 18 | 57 | 3 | 0 | 83% [71–93] |
| Local MiniLM embedding, one threshold | 41 | 2 | 73 | 9 | 0 | 91% [85–97] |
| Jev, M4 fixed policy (first replicate) | 31 | 0 | 73 | 2 | 19 | 83% [74–93] |
| Jev, one threshold | 46 | 1 | 74 | 4 | 0 | 96% [90–100] |

"One threshold" means a single cut chosen on M4's development pairs.

- **Jev ranks well but is badly calibrated.** AUC is 0.995, yet the best development cut is a "same" score of 0.04. The fixed
  0.90/0.10 policy leaves 19 pairs undecided that the scores already order correctly.
- **Jev is not clearly better than the free local model.** The gap is 4.8 points [−1.3 to 11.1].
- **The better Jev threshold depends on the price of a false merge.** The single cut wins until one false merge costs about 12
  correct decisions. Above that, the fixed policy wins because it made none.
- **M4's p-value was too optimistic.** One employer supplies 37 of the 125 pairs. Jev's lead over M4 similarity still holds: 24 points
  [11–38].

**These pairs are now used up.** They have been examined many times, so this table is exploratory. A new claim needs new pairs.

### How far the labels can be trusted

A second blind pass over all 135 held-out pairs answered four separate questions: employer, role, intake and place.

| Comparison with M4 labels | Agreement | Kappa |
| --- | ---: | ---: |
| Place ignored, as in M4 | 89.6% | 0.81 |
| Different cities count as different | 83.0% | 0.68 |

- Only 2 of 135 pairs flipped between same and different. The other 12 disagreements involve "unresolved".
- With second-pass labels Jev's single threshold falls from 96% to 92%, MiniLM's from 91% to 87%.
- **Both passes come from the same model family.** This measures consistency, not correctness. A person has checked none of it.

## 2. Cross-provider identity

2,909 adverts on one front-end provider have a counterpart at another provider, proven by a shared requisition number that no method
sees. The population is all 139,936 UK adverts at other providers.

### Candidate search only

| Route | Found in top 5 | Top 20 | Top 20, employer named differently | Index | Per query |
| --- | ---: | ---: | ---: | ---: | ---: |
| Same employer name, then title | 56% | 59% [35–83] | 0% | none | 0.4 ms |
| Title characters | 84% | 92% [88–96] | 95% | 28 MB | 4.0 ms |
| **Employer, title and place words** | **93%** | **98% [97–99]** | **98%** | **8 MB** | **1.2 ms** |
| The same, by characters | 93% | 97% [96–99] | 97% | 46 MB | 3.9 ms |
| MiniLM | 93% | 98% [96–99] | 96% | 205 MB | 1.4 ms |
| Characters and MiniLM fused | 94% | 99% [98–100] | 99% | 251 MB | 5.3 ms |
| *Upper bound: employer links already reviewed* | 96% | 99.5% [98–100] | 100% | none | 1.2 ms |

- MiniLM also needs about 10 minutes on 8 threads to embed 145,868 adverts. The gain over the word index is too small to justify it.
- The shipped M4 search refuses more than 5,000 records and takes about 0.1 s per query at that size. It found all 8 counterparts in
  a small check, but only with the counterpart placed in a sample of 5,000.
- The upper bound uses links derived from the same requisition numbers as the labels, so it is not a result.

### Matching only, given candidates

1,395 held-out adverts from 25 unseen recruiters; 1,374 of the 1,391 counterparts reached the matcher. Thresholds aim for 98%
precision on development recruiters.

| Method | Links right | Same title and employer, wrong vacancy | Otherwise wrong | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Exact name and title, single candidate | 568 | 1 | 0 | 99.8% | 41% [20–65] |
| Weighted similarity | 692 | 1 | 3 | 99.4% | 50% [27–72] |
| Fellegi–Sunter, corrected | 680 | 1 | 0 | 99.9% | 49% [26–71] |
| Logistic | 790 | 2 | 8 | 98.8% | 57% [32–78] |
| **Logistic with rival candidates counted** | **916** | **9** | **6** | **98.4% [97–100]** | **66% [54–78]** |
| Gradient boosting with rivals counted | 791 | 121 | 3 | 86.5% [61–99] | 57% [32–78] |
| MiniLM alone | 469 | 7 | 4 | 97.7% | 34% [21–50] |

- **Same-title vacancies are the hard part.** With at most one same-title candidate and places known, the best model links 98%. With
  two or more it links 54% when places are known and 1% when they are not.
- **Part of that is missing data.** 715 of the 2,909 adverts have several same-title vacancies. My extract lacks the advert's own place for 521 of
  them. Where both places are known, place alone settled 17 of 166 correctly, 2 wrongly, and left 147 tied.
- **Embeddings add little.** Without them the best model makes 911 right links instead of 916.
- **Missing counterparts cause false links.** With the true counterpart removed, the best model still links 269 of 1,391 (19%). Of
  those, 247 go to another vacancy with the same title and employer. Partial coverage is therefore a real source of false matches.

**Negative results.** Boosting did not transfer to new employers. The first Fellegi–Sunter fit learned "same employer" instead of
"same vacancy" and linked nothing. I diagnosed that on development data, but after seeing its test score; both versions are reported.

## 3. Employer relationships

21,626 UK register entities, 1,749 corporate groups. Test pairs with trigram similarity of 0.7 or more, each group counted equally:

| True relation | Share |
| --- | ---: |
| Same legal entity | 4% |
| Another company in the same group | 85% |
| No recorded relation | 11% |

- **Renamed companies are mostly unfindable by name.** 38% of renamed or restyled names share no word with the other name. Search finds
  41% within 20 candidates.
- **"No recorded relation" is noisy.** Of the 27 most similar such pairs with known postcodes, 14 share one.
- **Shared requisitions find links that names cannot.** They linked 18 employer-name pairs; name search finds 12 of them. On review, 14
  are one employer and 4 are different members of a group, so even this evidence needs a typed decision.
- **A register anchors few advert employers.** An exact name match gives one company for 8% of employer names (22% of adverts).

## 4. Recurring graduate intakes

170 blind-labelled pairs from 96 employers; 76 held-out pairs have a known answer.

| Method | Correct | Read two intakes as one | Read one as two | Undecided |
| --- | ---: | ---: | ---: | ---: |
| Title similarity | 57 [63–85%] | 18 | 1 | 0 |
| M4 year comparison | 69 [83–97%] | 7 | 0 | 0 |
| **Cycle parser** | **73 [90–100%]** | **0** | **0** | **3** |

- When only one advert states a cycle (25 pairs), the parser says unknown every time. Title similarity always decides.
- **Role wording is the remaining problem.** The parser plus a role-word rule gets 68 of 82 held-out opportunities right, with no false
  merges and 10 false splits. Plain title equality also gets 68, with 14 false splits.
- **A changed closing date is not a new intake.** In the retained tracker history, one employer extended dates on 12 of 175 listings.
- **Known parser gap.** When a word separates season and year, as in "Summer Analyst 2027", only the year is read. "Autumn Analyst 2027"
  then looks like the same intake. This affects 10 of the 328 sampled titles. I found it after scoring, so the parser is unchanged.
- The parser was frozen before labelling, but the same model wrote it and the labels. Expect lower accuracy on fresh data.

## Limits

- **No cross-provider advert text is retained,** so neither Jev nor any text matcher could be tested on cross-provider pairs.
- **The cross-provider pairs are one kind of case:** a careers front end over the same employer's back-office system, on one day. Agency
  reposts are not covered. A few recruiters dominate; the largest has 374 adverts.
- **Links between differently named employers required equal titles on at least three requisitions.** This favours title-based methods.
- **Time-separated testing exists only in the M4 pairs.** The other tracks are single snapshots or lack usable dates.
- **The registers cover larger UK organisations only.**
- **The intake sample was drawn from titles that state years,** so it cannot say how often intakes recur or are missed.
