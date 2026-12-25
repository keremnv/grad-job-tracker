# Independent evaluation of board discovery

25 December 2026. Part 1 used saved data. Part 2 was run live the same day with the owner's approval; [results](#part-2-results).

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

## Part 2: live test, plan fixed before the first request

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

## Part 2 results

179 of 204 employers were tested. The other 25, spread at random over the groups, did not fit under the request limit. The run made 2,833 of 3,000 requests, kept at least 1.0 s between requests to a host, and registered, routed and
activated nothing.

| Measure | Result | 95% range |
| --- | --- | --- |
| **Recall,** known boards | 26 of 51 (51%) | 38 to 64% |
| at Ashby and Lever | 18 of 19 (95%); the missing board no longer exists | 75 to 99% |
| at Workable and SmartRecruiters | 8 of 32 (25%) | 13 to 42% |
| **Precision,** boards that name the employer's website | 23 of 23 right; 14 of them proven both ways | 86 to 100% |
| **Coverage,** large employers: a board we handle | 2 of 74 (3%) | 1 to 9% |
| Large employers: another job system | 11 of 74 (15%) | 9 to 25% |
| Coverage, technology firms: a board we handle | 3 of 33 (9%) | 3 to 24% |
| **Cost** | 14 requests and 1.9 MB per employer on average; median 11 requests | |

**Misleading names.** For the collision group, 16 existing boards with the employer's likely name were read. 13 belong to other companies, 3 to the right one under another domain. All 16 name another website, so none was accepted.
A name alone would have been wrong 13 times out of 16.

**Guessing** confirmed 7 known boards the crawl could not reach, and 2 boards at technology firms, but **none for 74 large employers**, where it took 36% of the requests.

**Why boards were missed or sites not read**

| Cause | Employers |
| --- | ---: |
| Site could not be read | 41 of 179 |
| - asks for 3 to 10 s between pages, which the crawler treated as a refusal | 11 |
| - robots.txt redirects to an address outside the site | 8 |
| - refused: robots.txt or first page answers 403 | 9 |
| - no answer, moved, error or robots rule | 13 |
| Board linked, but in an address form we did not recognise | 3 known boards |
| Employer has moved to another provider since the data was collected | 1 (its new boards were found) |

**Large employers that run their own vacancy pages:** 6 of 74 were detected; by hand about 14. Only 3 carry standard `JobPosting` data.

### What the results decide

| Rule fixed beforehand | Outcome |
| --- | --- |
| 1. Wrong boards among `both_ways` | None in 14. Automatic *routing* of `both_ways` can be proposed to the owner; 14 is a small number |
| 2. Guessing under 2% for large employers | 0 of 74. It stays off by default for them |
| 3. Next provider | Teamtailor is linked most often (4 of 74, 5%, and 2 technology firms). Own vacancy pages are more common, which by the rule puts a general reader first, **but the reader I had in mind relies on `JobPosting` data that most of them lack.** Proposed instead: Teamtailor first, own pages as a separate experiment |
| 4. Recall under 60% | Yes, 51%. The largest causes were fixed first, below |

### Fixed after the test

- **Address forms:** `name.workable.com/jobs/...` and `careers.smartrecruiters.com/Name/part`. Re-reading the stored pages finds the 3 known boards, which would make recall 29 of 51. An engineering check, not a new result.
- **Requested delays** up to 10 s are now kept instead of ending the run. Checked live on the 11 affected sites with 96 of the remaining
  requests (2,929 in all): every site could be read, and 3 boards were found at 2 employers. None was a board we knew of, so recall is unchanged.

### What went wrong during the test

1. **First start stopped by hand after 198 requests.** The test network wraps IPv4 addresses in `64:ff9b::` IPv6 addresses, and the public-address check refused them. The wrapped address now decides. The stored send time was also taken before the wait
   for a host; it is now taken after.
2. **The connection dropped two minutes into the second start.** 185 runs were stored as completed searches that found nothing. They were set aside and repeated. A lost connection now stops the work, and a run that never read the site ends as `site_unreadable`.
3. The limit counts the 198 requests of the first start, but not 564 attempts that failed inside the test machine and were never sent.

**Limits:** one reviewer, judging by name and website. Truth can be out of date. The known group leans towards employers whose postings name a website. "Large employers" are UK employers that publish a gender pay gap link.
