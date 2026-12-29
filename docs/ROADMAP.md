# Roadmap

29 December 2026. Work from the top. Exit evidence for each release is in the [release record](ontology/releases/README.md).

## Now: application 1.1.0 and ontology release 0.1.0

1. Build and verify both release archives from `83566aa`.
2. Get the owner's final approval, then deploy with right to work on one board.
3. Separately approve each of these: the missing-run alarm, the Research agent's access, sponsorship, and an evening collection.

Sponsorship needs three good daily runs of the Lloyds graduate board first, so 31 December at the earliest.

## Open faults

| Fault | State | Next step |
| --- | --- | --- |
| Three Lloyds career sites fail repeatedly (main careers, undergraduate, higher apprentice) | Paused by the owner on 28 December. History kept. The automatic board limit is 57 instead of 60 while they are paused | Review the sites' limits and access terms in release 0.2.0, then resume or retire them and restore the limit |
| The health check cannot see an expired agent-connection key | Happened on 26 November. The key was replaced the next day. The connection showed no rejections on 28 December. A tested fix was written but never committed | Merge the fix after 1.1.0 ships. Owner checks the current key's expiry date |

## Next releases

| Release | Focus |
| --- | --- |
| 0.2.0 | More employers and job systems, starting with SuccessFactors |
| 0.3.0 | Degrees, grades and qualifications |
| 0.4.0 | Matching the same job, programme and employer across sites |
| 0.5.0 | Testing whether this helps agents answer better than plain search |

## Designed but never built

Checked against the code, tests and every branch on 28 December. On 29 December the owner set these aside as not significant now. Matching is separate and stays in the plan as 0.4.0. Do not start the others without a new owner decision.

| Design | What exists | What is missing |
| --- | --- | --- |
| **Learning from past recruitment seasons.** Remember each investigation of an employer, then use that history to decide when to look again and how much effort to spend ([design](archive/ARCHITECTURE_DECISIONS.md#acquisition-episodes-revisits-and-reusable-cases--21-december-2026)) | The crawler can record its choices and results. Only the link-choosing part was tried | No investigation history, comparison of past cases or season-based timing. **Neither built nor tested** |
| **Two weeks unattended.** Replay two weeks with a new role, a moved deadline, a softened requirement and a missing advert, then check the summary ([design](archive/c3/README.md#acceptance-scenario)) | The parts it would exercise | **The test was never written or run** |
| **Peak-season collection and rediscovery.** Twice daily at peak, weekly checks for new employer pages ([design](archive/b5/README.md)) | A database column for the peak interval. A safe evening run is prepared | Nothing reads the column. No peak dates or rediscovery timer. **Neither built nor tested** |
| **Private personal filters.** Degree, grade and availability | One line in the decisions | **Neither built nor tested** |
| **Opportunities and programmes.** One record for a graduate scheme across years, sites and adverts, including real reopenings ([design](archive/ARCHITECTURE_V0_1.md#domain-model)) | Empty tables. Tried on invented examples. Pair matching was tested on real adverts | Nothing in the product creates one |
| **What did we know then?** Rebuild past answers and record corrections ([design](archive/ARCHITECTURE_DECISIONS.md#d7--evidence-and-history)) | Past versions and dated claims are kept. Full replay passed on [invented examples](archive/c7/README.md) | No replay tool, and nothing writes corrections |
| **Pay, location and role as evidence-backed claims** | Empty tables. The live system has the providers' own fields | No extraction |
| **Does it help agents?** Same questions before and after, scored for accuracy, time and effort | Seven tasks tried on the November system. Condition search tested in December | The before-and-after comparison, planned as 0.5.0 |

## Parked ideas

The learned crawler, learned similarity and relational deep learning, automatic recomputation planning (level 3), INCEpTION for reviewing labels, ESCO and HECoS codes, and a fuller employer module. Reasons are in the [archived register](archive/ARCHITECTURE_DECISIONS.md).
