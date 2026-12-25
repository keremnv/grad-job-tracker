# Independent evaluation of board discovery

25 December 2026. Part 1 is done, offline. **Part 2 needs the owner's approval; no request has been made.**

Earlier pilots drew employers and websites from job-board data, so agreement between the two was partly built in. Here employers and websites come from elsewhere. Pilot 5's 147 of 173 after fixes, and all replays,
are engineering checks and are not used as evidence below.

## Part 1: what saved data can show (`eval_independent.py`)

| Population | Source | Employers with their own website |
| --- | --- | ---: |
| Large employers | UK gender pay gap register 2025, 250 or more staff | 4,457, of which 312 in technology, telecoms or publishing |
| Young technology firms | Company links on investor, university and science-park pages | 638 |

Truth is a board whose own postings name the same website. It exists only for boards with UK postings in the saved data, so **coverage is a lower limit** and recall is an estimate.

| Question | Large employers | Technology firms |
| --- | ---: | ---: |
| Known board at Ashby or Lever | 32 (0.7%) | 39 (6.1%) |
| Known board at Ashby, Lever, Workable or SmartRecruiters | 132 (3.0%) | 52 (8.2%) |
| **Name recall:** Ashby or Lever board name produced by the guessing rules | 26 of 32 (81%) | 33 of 39 (85%) |
| Same, by searching lists of known boards (no request) | 27 of 32 | 35 of 39 |
| Name recall at Workable and SmartRecruiters | 38 of 100 | 7 of 13 |

**A name alone is not safe; the website check is safe but strict.** Among large employers, 79 guessed names belong to a board whose website is known:

| | Boards | By hand |
| --- | ---: | --- |
| Board names the same website | 64 | All 64 are the right employer (0 wrong; with this sample the true rate could still be up to 4.6%) |
| Board names another website | 15 | 12 are the same firm or group on a second domain, 3 are other companies |

So the check stopped 3 wrong boards and 12 right ones. Another website therefore means "ask", not "wrong". One reviewer, working from names and general knowledge, without visiting the sites.
Another 245 guessed names hit a board whose website is unknown (108 of them at Greenhouse, whose data gives none).

**Several boards per employer:** 14 of 2,195 websites (0.6%) across the four providers. By name or website over 26 job systems, 23 of 514 large employers (4.5%) use more than one.

**Which systems large employers use.** 514 of about 4,450 have any UK posting in the data; nothing is known about the rest.

| Handled in this branch, some only partly | Employers | Not handled | Employers |
| --- | ---: | --- | ---: |
| Workday | 78 | Teamtailor | 52 |
| SmartRecruiters | 70 | SuccessFactors | 50 |
| Workable | 56 | Pinpoint | 29 |
| Greenhouse | 30 | Eightfold, iCIMS | 21 each |
| Ashby | 23 | Oracle | 20 |
| Lever | 10 | Dayforce, BambooHR | 18, 16 |

262 use at least one handled system and 252 only others.

**Reading:** guessing works about as well as in the pilots, but for large employers it hardly matters, because so few use Ashby or Lever. Provider coverage is the limit there, not search skill.

## Part 2: live test, fixed before the first request

**Questions, kept apart**

| Measure | Definition |
| --- | --- |
| Discovery recall | Employers with a known board where the run finds that board |
| Confirmation precision | Boards called `both_ways` or `board_only` that hand judgement says are the right employer's |
| Coverage | Share of randomly drawn employers with a handled board, another job system, their own job pages, or nothing found |
| Cost | Requests per employer, by group |
| Failure modes | Site unreadable, robots.txt, refused, page needs JavaScript, no careers link, budget used up, name not produced, board names another website |

**Sample:** 204 employers, none used in an earlier pilot, drawn with a fixed seed by `eval_live.py draw`. SHA-256 of the private list: `46ffc55b4ee0137094592db06fcf3de8ab1ce5e63517c3a3d5c37cc8aa144bc7`.

| Group | Employers | Tests |
| --- | ---: | --- |
| General | 80 | Random large employers, mostly outside technology. Coverage |
| Technology | 40 | Random young technology firms. Coverage |
| Known board | 60 | Recall: 22 at Ashby or Lever, the rest at Workable or SmartRecruiters |
| Name collision | 24 | An existing board has the employer's likely name, but its owner is unknown. These boards are read whatever the site says. Precision |

**Run:** the default full run with guessing on. Keyword ranking, no model, no cost. One pacer for all workers: at most one request per second per host. robots.txt is obeyed and a host that refuses is not asked again.
Disposable database without network. Nothing is registered, routed or activated.

**Limit: 3,000 requests** in total to the employers' public websites, Ashby and Lever. Expected: about 2,600. Order is random, so an early stop still covers every group.

**What each result would decide, fixed now**

1. Any wrong board among `both_ways`: review stays compulsory everywhere, and the cause is fixed first. None wrong: automatic *routing* of `both_ways` can be proposed; activation stays a separate decision.
2. Guessing confirms under 2% of the general group: it stays off by default for large employers.
3. The next provider is the one linked most often in the general group, if at least 5% link to it. If employers' own job pages are more common than any one provider, a general reader for them comes first.
4. Recall below 60% in the known group: fix the largest failure mode before adding providers.

**What it still cannot show:** small groups give wide margins (about ±11 points for 80 employers). Known boards come from saved postings, so employers that post rarely are missing. "Nothing found" does not mean no jobs.
