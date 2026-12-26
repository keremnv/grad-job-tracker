# Where the project stands: independent assessment

25 December 2026, by the coding agent. **Recommendations are proposals, not approved decisions.** Each point says whether it is measured here, taken from an earlier report, or a hypothesis.

## Summary

The evidence layer and discovery are sound. The larger risks are elsewhere: a lot of finished work that nothing uses, and records spread over branches. Three things matter most, in this order (updated after the live test):

1. **Bring the finished work into `main` in reviewed steps.** None of it is there.
2. **Cover the job systems that large employers use.** That limits reach more than search does.
3. **Stop widening the ontology** until something reads it.

## What blocks what

| Issue | Blocks | Evidence |
| --- | --- | --- |
| Recovery with real owner rows, the scheduled backup and the 2 GB host is untested | Any production rollout | Earlier reports. Rehearsals used public tables and synthetic owner rows |
| Ontology work is unmerged: 225 files and about 31,700 added lines before this branch | Rollout, and everyone who starts from `main` | Measured |
| No single place says which employer a board belongs to | Automatic activation only | Three candidates: `discovery_outcomes.employer`, `discovered_boards.employer_id`, `sources.employer_id` |
| Wrong-match rate on new employers | Routing without review | 0 wrong of 64 offline and 0 of 23 live. The owner decides |

Nothing above blocks development. **Can go ahead independently:** more job systems, employers' own job pages, a sponsorship field. **Can wait:** M5 extraction, entity resolution, new claim types.

## Area by area

### Employer identity: take the ideas, not the branch

- `feat/m2-identity-verification` was finished on 29 November and still conflicts with this line in four files (measured).
- **Leaving it unmerged had a cost.** M6d found and fixed three faults again that the branch had already documented: the 512 KB page limit, `http://` websites, and `x.com` matching inside other names.
- The unified run now produces the main thing its verifier fetched for: proof in both directions, from stored pages.
- **Proposed:** port its evidence tiers, owner review queue and retry rules as migration 0024 or later, and leave its separate fetcher behind. Then retire the branch.
- Its approved rule stands: one-way evidence never activates a source. `board_only` is one-way.

### Providers and employers' own job pages: the main lever

- Ashby and Lever cover at least 0.7% of large employers and 6% of young technology firms. Of 514 large employers with postings in the data, 252 use only systems we cannot read (all measured, [details](INDEPENDENT_EVALUATION.md)).
- An earlier study ranked Oracle, SmartRecruiters and SuccessFactors first, but its employers came from job-board data. In the independent population Teamtailor and SuccessFactors lead, and Oracle is sixth.
- **The live test agrees:** only 2 of 74 random large employers had a board we handle, 11 another system, and about 14 their own vacancy pages.
- I expected one general reader for standard `JobPosting` data to replace several adapters. **The test does not support that:** 3 of those 14 carry it. Teamtailor is the better next step.
- Most large employers' vacancies will stay out of reach for some time. For them, lists from job sites or manual leads may be worth more than further crawling (hypothesis).

### M5 extraction: defer, with one exception

Stored public adverts, counted by keyword patterns (not labelled by hand). 367 current adverts pass the owner's screening:

| Fact | Adverts stating it | Already stored? |
| --- | ---: | --- |
| Deadline | 46 | Yes, 44 by the ordinary collector |
| Minimum grade | 7, from 2 sources | No |
| Visa or right to work mentioned | 43 | No |
| Answer on sponsorship | 50, from 6 sources | No |

- This **replaces my earlier advice** to work on deadlines and grades: the first is solved without the ontology and the second is rare here.
- **Proposed:** if anything, a small sponsorship field on the existing posting tables, checked against about 100 labelled adverts. No M5 backfill: it would double the database (346 to 691 MB) for 112 claims.
- Today's sources lean towards technology firms. Large graduate schemes may state grades more often, so count again after coverage grows.

### Entity resolution: defer

- Its job is to join the same vacancy seen in several places. Only 0.6% of websites, and 4.5% of large employers, use more than one board, and we collect from employers directly. There is little to join yet.
- The 83 to 84% result rests on 125 pairs and one reviewer. Keep the data set; add a second reviewer only when a second source per employer exists.

### Consistency between the layers

- **48 ontology tables: 13 have no code that writes them, and no agent or owner tool reads any** (measured by searching the code). The empty ones include programmes, opportunities, and role, location, pay and condition claims.
- Adverts live in two forms: `posting_versions`, used by everything, and `document_versions`, used by the ontology.
- **Proposed rule:** a new table or concept needs a writer and a reader in the same change. Leave the empty tables out of the first rollout if the migrations can be split; otherwise mark them unused.

### M6 production qualification

Unchanged and still required. Smaller steps make it easier: registration, routing and discovery (0016, 0017, 0021 to 0023) are useful without the analysis tables (0018 to 0020). Whether the migrations can be split that way is untested.

## Are architecture and decisions well recorded?

Mostly. Decisions have reasons and evidence, and failed ideas are kept. Weak points:

- **Location:** `docs/evidence-decisions` holds 103 commits outside this line, and the identity decisions sit on their own branch. This is how three faults came to be fixed twice.
- **Status:** approved decisions and engineering choices were mixed. [The new record](DECISIONS_M6E.md) marks each one.
- **Stale text:** the roadmap still listed work that had been done. Corrected.

## Proposed order

1. Split this chain into reviewable pull requests for `main`, with no deployment.
2. A Teamtailor adapter, after checking its feed and terms.
3. Identity tiers and one authority for board ownership (0024).
4. An experiment on employers' own vacancy pages.
5. Recovery rehearsal with owner rows, then a rollout plan.
