# Roadmap

1 January 2027. Work from the top. Exit evidence for each release is in the [release record](ontology/releases/README.md).

## Now: application 1.2.0 and ontology release 0.1.0

1. Done 29 December: both release archives from `83566aa` built and verified. Their code is identical to the pair that passed the ARM64 installation.
2. Done 30 December, 17:20–17:26 UTC: deployed with right to work on one board ([register](ontology/releases/DEPLOYMENTS.md)).
3. Done 31 December: first readings checked, four adverts, all correct. Still to do: restore the new database backup locally within days.
4. Done 31 December, 14:33–14:35 UTC: 1.1.1 deployed with eight more boards. Their first daily collection on 1 January published in full.
5. Done 1 January, 18:17–18:20 UTC: 1.2.0 deployed with Databricks and eleven SuccessFactors boards. Still to do: check their first daily collection on 2 January.
6. Separately approve each of these: the missing-run alarm, the Research agent's access, sponsorship, and an evening collection.

Sponsorship needs three good daily runs of the Lloyds graduate board first. Met on 29, 30 and 31 December. It now needs the owner's approval.

## Open faults

| Fault | State | Next step |
| --- | --- | --- |
| The health check cannot see an expired agent-connection key | Happened on 26 November. The key was replaced the next day. The connection showed no rejections on 28 December. Fixed in 1.1.1, live since 31 December | Owner checks the current key's expiry date |
| A failed check of a new board does not record why | Seen on 1 January with G-Research. Daily collection does record the reason | Use the same reason codes for these checks |

## After 1.1.0

Proposed order, 29 December. The owner wants to return to reading adverts later. The rest is not yet agreed.

1. **Failures (1.1.1).** Live since 31 December. Records why a collection failed, stops asking a site that refuses us, and detects a rejected connection key. Emails the owner on a board's third failed day in a row, or at once when at least half the boards fail.
2. **Coverage (0.2.0).** The owner approved eight boards on 31 December: Squarepoint, Hudson River Trading, mthree, Mako, Winton, Mytos, GitLab and Harbor. Their links on employer sites, or their job numbers, were checked first. They held 19 of the 29 priority adverts on the 12 boards that were waiting. Added with 1.1.1 on 31 December. All eight published on 1 January. The owner then raised the automatic limit from 65 to 150. 92 more boards qualify, holding 3 priority and 166 review adverts. Four boards stay out because no employer page points to them. Next, use the December [employer source research](https://github.com/keremnv/grad-job-tracker/tree/66a21390bbacd845e156e7dbfa58b13705920a1d/docs/employer_sources): it names 880 employers with UK graduate, intern or placement adverts, 202 of them on Greenhouse, Ashby, Lever or Workable and 160 on Workday. It was tested in a disposable database and is not live. On 1 January these sources gave a shortlist of 63 employers with graduate software, data, cyber, quant or engineering adverts. 51 use systems we can already collect. 25 of their boards were confirmed, ten of them went live the same day and three more qualify automatically. Ten are on Workday and wait for slower reading: all ten answered with a rate limit (HTTP 429) when five were read at once, and the first one did so again on a slow retry about an hour later. The cause is not proven. One was tried from the collection server on 1 January after 1.2.0 went live: G-Research failed its single check in under a second, reason not recorded. None should be added until such a check succeeds. Asking for less helps there: the Lloyds Graduate board succeeded on all four days from 29 December to 1 January, after its three sister boards were paused. Databricks went live with 1.2.0. 12 use SuccessFactors: eleven went live with 1.2.0.
3. **Reading adverts (0.3.0).** See below.
4. **Matching (0.4.0).** Yearly intakes first, then the same job on two sites as suggestions only, then employer groups. It follows coverage because missing adverts cause false links ([results](ontology/m6/er/RESULTS.md)).
5. **Does it help agents? (0.5.0)** Set aside with the designs below unless the owner reopens it.

### Reading adverts: where we left it

The path from advert to ontology is built and tested: collect, mark up, read, store with the exact words, redo what changed, answer. Reading is the weak part, so improve that before adding architecture.

| Information | State |
| --- | --- |
| Right to work, sponsorship | Ready for a small pilot |
| Citizenship, clearance | Readers exist but missed the accuracy target. Start here: "if required" wording and optional sections |
| Dates and timing | Works but finds little |
| Degrees and grades | Experimental, no claims from the saved adverts. Next after citizenship and clearance |
| Pay, location, role | Empty ontology tables. Only the job sites' own fields |

- **One type at a time:** collect real examples, agree the answers, improve the reader, test on unseen employers, then switch on.
- **Open question:** rules or a small language model for degrees and grades. Compare both on the same examples. Reject any quote that is not in the advert. Keep the rules unless the model is clearly better. A paid model needs the owner's approval and a budget.
- **Limit:** AI wrote most test answers. A person needs to check a small sample before the scores count as more than provisional.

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
