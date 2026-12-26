# Decisions: one discovery run per employer (M6e)

25 December 2026, branch `feat/m6e-unified-discovery`. Continues [M6d](DECISIONS_M6D.md) (1 to 26). Evidence: [independent evaluation](INDEPENDENT_EVALUATION.md), [assessment](ASSESSMENT_M6E.md).

**Status:** *Approved* = decided by the owner. *Built* = engineering choice in this branch, reversible, not deployed, open to objection. *Proposed* = needs the owner.

## Standing owner decisions

One-way evidence never activates a source (29 November). No browser on the server, keyword ranking, and guess-and-check (25 December). No merge, deployment, activation or live request without explicit approval.

## Built

| # | Decision | Why |
| --- | --- | --- |
| 27 | Site crawl, board check and guessing are one run with one plan, budget, transport and evidence store. The plan lists every board page it may read before it starts | Two steps had two sets of limits and two kinds of record |
| 28 | Order: boards already on file, then the site, then guesses, and guesses only if the site named no board. Replaces the order in the M6d handover | On saved pages of 200 employers: 181 found with 1,867 requests. Guessing first: 183 with 2,883 |
| 29 | A confirmed board does not end the default run. `quick` ends it, for wide sweeps | Stopping saves about 2 requests per employer and lost 2 of 117 boards. 6 of 110 employers had several |
| 30 | The board's own page is stored, with its website link as an exact quote. Replaces decision 23, where only a digest was kept | Same evidence standard as every other page, and nothing needs fetching twice |
| 31 | `board_evidence` reports each direction: `both_ways`, `site_only`, `board_only`, `conflict`, `other_site`, `not_confirmed` | "Confirmed" in decision 22 meant one direction only. This matches the approved identity tiers |
| 32 | Websites are compared by registered domain, with shared hosting services kept apart | Exact hosts would refuse 25 of 137 boards that name the employer's own domain. The activation gate still compares exact hosts |
| 33 | Another website on a board means "ask", not "wrong" | 12 of 15 such boards belonged to the same firm or group |
| 34 | `HostPacer`: one request at a time and one second between requests per host, across all runs in a process. A refusing host is not asked again | Employers share the board hosts, so a delay inside each run does not limit them |
| 35 | Boards on file are searched before anything is guessed (`listed_boards`) | Costs no request and finds 62 of the 71 known Ashby and Lever boards in the independent lists |
| 36 | `record_board_evidence` gives a routed board its identity result from the stored run, for `both_ways` only | Uses proof already held. Review is still required before routing, and activation checks are unchanged |

Removed: `register_board_guess`, `crawl_board_match`, `find_boards` and `pilot_guess.py`, all replaced by the above. They remain at `43d8f6b`, which reproduces pilot 5. No migration was needed.

### Added after the live evaluation

| # | Decision | Why |
| --- | --- | --- |
| 43 | A `64:ff9b::/96` address is judged by the IPv4 address inside it | IPv6-only networks use it for ordinary sites. A private address inside is still refused |
| 44 | When five different sites in a row do not answer, the shared pacer stops everything and the runs end as failed, `connection_lost` | An outage had been stored as 185 finished searches |
| 45 | A run that never read the employer's site ends as `site_unreadable` | "Finished, nothing found" was untrue |
| 46 | A delay of up to 10 s requested in robots.txt is kept, in the run and across runs. Longer ones still end it | Largest single cause of unread sites: 11 of 41. More polite, not less |
| 47 | Two more address forms for Workable and SmartRecruiters | 3 of 51 known boards were linked but not recognised |
| 48 | Guessing stays off by default for large employers | 0 of 74 confirmed, for 36% of the requests |

## Proposed

| # | Proposal | Main reason |
| --- | --- | --- |
| 37 | *Approved and done, 25 December.* Live evaluation: 204 employers, at most 3,000 requests | [Results](INDEPENDENT_EVALUATION.md#part-2-results) |
| 38 | Port the identity branch's tiers, review queue and retry rules as migration 0024 or later; drop its fetcher; retire the branch | Its fetching is now covered, and it conflicts in four files |
| 39 | Add Teamtailor next; study employers' own vacancy pages as a separate experiment | Teamtailor leads in both independent samples. Own pages are more common, but only 3 of about 14 carry `JobPosting` data |
| 40 | Pause M5 backfill, new claim types and entity resolution | Little to extract or join yet, and nothing reads the results |
| 41 | A new table needs a writer and a reader in the same change | 13 of 48 ontology tables have no writer, none has a reader |
| 49 | Let `both_ways` boards be routed without manual review. Activation keeps its own checks | 14 of 14 right live, 64 of 64 offline by the website rule. A small sample, so the owner may prefer to wait |
| 42 | Bring the ontology chain into `main` through several reviewed pull requests, without deployment | Unmerged work was built twice |

## Engineering checks, not validation

The 200 replayed employers are pilots 3 and 4, whose pages were used to write the rules. For the 110 found by the crawler, the board's page was assumed to name the site, so the figures for `quick` are its best case.

## Owner continuation (26 December)

See [M6f decisions 50–57](DECISIONS_M6F.md) for the approved consolidation direction, original ontology objectives, and standard-crawler evaluation. Proposals 40–41 are not adopted as general architecture policy; proposal 42 proceeds through draft/reviewed increments. Proposal 49 remains open. Historical evaluations above are unchanged.
