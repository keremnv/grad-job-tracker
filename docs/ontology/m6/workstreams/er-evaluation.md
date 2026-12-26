# Workstream D: entity-resolution evaluation

26 December 2026 · Branch `exp/m6g-er-evaluation` from `8b40136` · [Results](../er/RESULTS.md) · [Method](../er/README.md)

**Status: offline evaluation complete; nothing is approved for production.** No live request, model call, canonical merge, schema change
or migration was made. No person has checked the reviewed labels yet.

## Recommendation

**Pause spending on Jev. Improve evidence and candidate search, and get a person to check labels.**

- The retained tracker snapshot covers 57 employers, and none appears on two providers. Cross-provider matching has nothing to do yet.
- With equal tuning, Jev's lead over a free local model is 4.8 points [−1.3 to 11.1].
- The larger losses are elsewhere: same-name candidate search loses 41% of cross-provider counterparts.

## Proposed order of evidence

| Step | Evidence | May produce | Must not do |
| --- | --- | --- | --- |
| 1 | Same provider record | Same listing | Treat a new closing date as a new intake |
| 2 | Employer link: shared requisitions, register number, reviewer | Proposed employer link, typed as same employer or group member | Use name similarity as proof |
| 3 | Requisition number within a linked employer | Proposed same vacancy | Match on the number alone: 28 collisions across 22 name pairs |
| 4 | Word index over employer, title and place | Up to 20 candidates | Decide anything |
| 5 | Stated cycle | Proposed "different intake", or unknown | Guess when one side states none |
| 6 | Classical score with rival count | Proposal for review, or no decision | Accept when rivals tie, or assume the counterpart was collected |
| 7 | Text model such as Jev | Ranking of the unresolved remainder | Write a resolved claim |

### Connection to the ontology

- **Each proposal is one `IdentityClaim` with one target,** status proposed, pointing to an assertion that names both record versions, the
  evidence type and the method version. A reviewer resolves it. Withdrawing a claim leaves the listings and evidence untouched.
- **Employer, opportunity and programme claims stay separate.** The same programme with a different intake is a programme claim and two
  opportunities.
- **"No decision" needs a reason:** tied rivals, no candidate, missing evidence or conflicting evidence. It is not a negative label.
- **Gap: v0.2 has no relation between employers.** In the registers, 85% of similar-name pairs are members of one group. Without a typed
  relation (member of group, brand of, renamed from) a reviewer can only merge them or lose the fact. This is a proposal; I changed no
  schema.

### Worked example (invented employers)

Query: Northfield Bank plc, "Risk Analyst - Summer 2027", Leeds.

| Candidate | What names and titles suggest | Correct handling |
| --- | --- | --- |
| NFB Careers, same title, Leeds | Employer names share almost nothing (0.03), so same-name search never finds it | Word search finds it by title and place. Once the employer link is reviewed, a shared requisition supports a same-vacancy proposal |
| Northfield Bank plc, "Risk Analyst - Autumn 2027", Leeds | Same employer; the year rule calls it the same intake | The cycle parser says different intake: possibly one programme, two opportunities |
| Northfield Insurance Ltd, same title, Leeds | Identical title and a similar name | Possible group member. No opportunity link without employer evidence |

## Decisions made

| Decision | Alternative rejected | Reason |
| --- | --- | --- |
| Four typed answers instead of one label | Keep M4's single label | One label hides whether employer, role, intake or place caused an error |
| Shared requisitions and company numbers as hidden labels | More model-written labels | Evidence is independent of what the methods see |
| Resample whole employers | Resample pairs, or McNemar | A few employers supply most pairs |
| Freeze data and parser before review | Improve them while labelling | Prevents fitting to the labels |
| Train on provider evidence only | Train on reviewed labels or Jev scores | Avoids circularity and learning from a restricted model |
| Keep the failed Fellegi–Sunter version in the results | Report only the repaired one | Its test score had been seen |
| Leave the parser gap unfixed | Patch and rescore | The test pairs are used |
| No change to `src/` | Replace the M4 candidate search now | It needs a design decision and a fresh check first |

## Evidence quality

- **Strongest:** candidate-search recall. Its labels are independent of the methods, except that differently named employers were linked
  only when at least three requisitions had equal titles.
- **Moderate:** cross-provider matching. Same evidence, but the extract lacks many places and a few recruiters dominate.
- **Weaker:** intake and text-pair results. One model family wrote the labels and most of the code. The second pass was blind to scores,
  but the model had seen M4 material before.
- **Used up:** M4's 135 held-out pairs. Do not use them to choose another method.

## Cost

| Item | Measured or estimated |
| --- | --- |
| This evaluation | No paid call beyond the coding session. Local CPU only, about 0.9 GB peak memory |
| Word index, 139,936 adverts | 2.5 s to build, 8 MB, 1.2 ms per query (measured) |
| MiniLM, 145,868 adverts | 597 s on 8 threads, 205 MB of vectors (measured) |
| Jev | $0.056 for 600 calls in M4 (measured), about $0.09 per 1,000 calls |
| Jev on 1,000 new adverts, 20 candidates each | About $1.90 (estimate) |
| Jev on unresolved cases only, about a third of adverts, 5 candidates each | About $0.16 (estimate) |

Price is not the obstacle. Untested benefit and unchecked labels are.

## Future paid test (not run, needs approval)

Run it only after a person has checked labels and advert text exists for cross-provider pairs.

- **Question:** does Jev beat the best free method on cases that evidence and rules leave unresolved?
- **Sample:** 300 new pairs from employers unused so far, at most 10 per employer, labelled by two people.
- **Model and calls:** `typesafe/jev-1.16-20261216`, 300 pairs, three replicates, 900 calls.
- **Budget:** about $0.09 expected, $0.25 hard cap.
- **Fixed in advance:** thresholds from separate development pairs, and one main comparison against MiniLM.
- **Stop if** the cap is reached, more than 2% of calls fail, or the first 100 pairs show two or more false merges.
- **Adopt only if** the interval for its gain over MiniLM excludes zero with no more false merges.

## Owner decisions

1. **Check 30 cases.** The private sheet `check_by_kerem.csv` holds the 14 text-pair disagreements, 10 intake pairs and 6 employer links.
   This is the most useful next step.
2. **What is an Employer:** the recruiting brand or the legal company? Registers identify companies; adverts usually name brands.
3. **Employer relations:** add a typed group, brand or rename relation to the ontology?
4. **Place:** are different cities one opportunity? Counting them as different changes 8 of M4's 50 held-out "same" labels.
5. **Candidate search:** approve a design for a word index in place of the 5,000-record search?
6. **Future collection:** when a new source is approved, keep requisition, URL and place together for each advert. My extract could not
   be joined reliably without that.

## Integration note

- **Added:** `docs/ontology/m6/er/`, this file and `tests/test_m6g_er.py`.
- **Changed:** no existing file. No migration, dependency, schedule or workflow change.
- **Conflicts:** none expected; all paths are new. The architecture and milestone registers were left alone as instructed.
- **Dependencies:** evaluation-only packages listed in the method. The new tests need only the standard library; five are skipped
  without numpy.
- **Tests:** `PYTHONPATH=src python -m unittest tests.test_m6g_er` runs 17 tests. The full offline suite,
  `PYTHONPATH=src python -m unittest discover -s tests -p 'test_*.py'`, passes 517 tests with 6 skipped.
