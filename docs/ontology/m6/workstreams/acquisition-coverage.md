# Workstream B: site crawling and provider coverage

26 December 2026 · branch `exp/m6g-acquisition-coverage`, from `8b40136` · offline only, nothing deployed or routed

Employers appear by evaluation ID only. Raw pages, names and per-site results stay in the private report folder.

## Result

| Question | Answer | Status |
| --- | --- | --- |
| Move the crawler to Scrapy? | **No.** It finds no additional board under our rules, costs about 45 MB more memory, and its defaults break those rules on 45 of 408 sites. | Recommended |
| Can the crawler find more boards? | Yes, slightly: 175 instead of 172 of 280 known boards, plus one new board in the independent group, for the same number of requests. | Implemented here |
| What limits coverage most? | Job systems we can't collect. In the independent group of 74 large employers, 3 name a board we can collect and 11 name only another system. The second number used to be invisible. | Implemented here, read-only |
| Is Teamtailor ready? | A reader exists with synthetic tests. **No real feed has been read**, so it is not routed. | Needs a live check |
| Which provider next? | Teamtailor adds the most employers (49), but almost no graduate technology jobs in the saved data (1 employer). SuccessFactors adds 48 and 10. Check Teamtailor live, then build SuccessFactors. | Recommended |

## 1. Scrapy against the present crawler

**Method.** 408 saved sites (179 from the independent evaluation, 229 from earlier pilots), each replayed with the same seed, hosts, parser, ranking and 24-request limit. Boards on file, guesses and quick mode were off, because the Scrapy versions have none. A page that was never saved counts as a failure, so a version that leaves the recorded path is judged on less than it would see live.

- **Present:** the M6e crawler.
- **Stock:** the M6f probe with Scrapy's own robots and redirect handling.
- **Guarded:** the M6f probe, with Scrapy's scheduler but every fetch made by our crawler.
- **Policy:** new here. Scrapy owns the queue, duplicates, robots, redirects and scope, with our rules in its extension points.

| | Present | Stock | Guarded | Policy |
| --- | ---: | ---: | ---: | ---: |
| Known board found (of 280) | 169 | 170 | 169 | 169 |
| Same boards as present (of 408) | 408 | 407 | 408 | 408 |
| Same pages in the same order (of 408) | 408 | 300 | 352 | 393 |
| Fetches our rules forbid (sites) | 0 | 55 (45) | 0 | 0 |
| Requests | 2,679 | 2,886 | 2,795 | 2,687 |
| Megabytes | 425 | 403 | 410 | 420 |
| Unsaved pages asked for | 218 | 502 | 387 | 246 |
| Peak memory, median of 30 single-site runs | 29 MB | 83 MB | 82 MB | 74 MB |
| Whole process, median of the same runs | 0.39 s | 1.47 s | 1.46 s | 1.29 s |

The Scrapy versions' byte totals are low partly because unsaved pages count as zero.

- **The one extra board is an artefact.** S009's page was cut at the old 2 MB limit. The probe read the partial body; live Scrapy would have discarded it, and our crawler now allows 4 MB. Six of 3,976 saved pages were cut this way.
- **Harder sites change nothing.** On the 22 sites with failed responses, 31 with refusals, 175 with redirects and 43 with script shells, no version named a different board, apart from S009.
- **Evidence.** The guarded version stored the same receipts, links, choices and batches as the present crawler on 180 of 408 sites. It scores all links of a page in one batch and re-reads language versions of pages already read.
- **Order.** By default, Scrapy spreads requests over hosts before priority and picks the next page before the last one is ranked. The policy version needed two settings to undo that. 15 sites still differ; I did not trace the cause of each.

### Failed responses

Local server, both sides limited to 10,000 bytes and 2 seconds:

| Response | Present crawler keeps | Stock Scrapy keeps |
| --- | --- | --- |
| Larger than the limit | First 10,000 bytes, marked incomplete | Nothing |
| Cut short or stalled | Status 200, marked as a transport failure | An error without status |
| Redirect | The redirect itself, so the next address is checked first | The page it leads to; the redirect is followed automatically |
| Compressed without being asked | The bytes as sent | The decompressed text |

### Who would own what

| Concern | Could move to Scrapy | Must stay ours |
| --- | --- | --- |
| Queue, priority, duplicates | Yes, with two non-default settings | Language and filter versions of one page; the stored list of alternatives |
| Retries | Must be off | One attempt per receipt |
| Allowed hosts | The hook | Exact hosts; Scrapy also admits subdomains |
| robots.txt | The hook | Refusal when it is blocked, unreadable or a challenge page; Scrapy treats these as permission |
| Crawl delay | Delay per host | Reading the requested delay, sharing it between runs, stopping when it is too long |
| Redirects | The hook | At most two, within scope, each with a receipt |
| Time and size limits | Partly | Budget reserved before sending; partial bodies kept |
| Address checks and pinning | No | All of `PublicTransport` |
| Evidence, candidates, board checks | No | All |

**Code.** The present engine is 216 code lines, plus 36 for pacing and 53 for robots. The policy version needs 140 and still imports our parser, ranking, address rules and robots reader. It has no board checks, guesses, quick mode, stored evidence or enforced pacing. It would also add Twisted and other packages (about 51 MB installed).

**Decision proposed: keep the present crawler.** Reconsider if one run must read many sites at once, or if we need Scrapy's wider ecosystem. The policy version and its contract test stay as the starting point.

## 2. Crawler changes

Before and after on the same 408 sites, this time with stored plans (board checks and guesses on for the 179):

| | Before | After |
| --- | ---: | ---: |
| Known board found (of 280) | 172 | 175 |
| Sites naming any board | 187 | 191 |
| Requests | 3,885 | 3,885 |
| No board, but another job system named | not reported | 17 |

1. **Board addresses built in script.** Some sites write `'https://api.ashbyhq.com/posting-api/job-board/' + BOARD`. The crawler now resolves this when exactly one quoted value in the page defines the name. Both halves are stored word for word. It resolves T057, T059, T071 and V017 (V017 was already found by another route), and refuses T030 (no value) and V162 (four different boards).
2. **Workday application forms.** A link ending in `/apply` now names its career site. This gave V125 its board.
3. **Other destinations.** `other_destinations(conn, run_id)` lists, from links already stored, the job systems we can't collect and careers links to hosts outside the scope. It reads only: no candidate, no wider scope. It should also work on earlier runs, since it needs only stored links, but I have not tried that. In the independent group it names another system for 11 of 74 employers, and an outside careers site for 15. Some of those are the employer's second domain; many are charities, schools or news sites, so a person must decide.
4. **The site's own job feed.** A `/jobs.rss` announced by a careers site for its own host is stored as evidence, because this is how a Teamtailor site on an employer's own domain shows itself. The crawler never fetches it. Only V094 has one.

Rule 1 was written after seeing these cases, and there is no held-out sample. The gain is three technology firms from the pilots, not a rate to expect elsewhere. Every board found still needs the existing review.

**Tried and not adopted:**

| Idea | Result |
| --- | --- |
| At most 5 pages per folder | 7% fewer requests, no board gained or lost |
| At most 3 pages per folder | 10% fewer requests, loses one known board (T046) |
| 1 page per job folder | 2% fewer requests, no board gained |
| `join.smartrecruiters.com` links | Both employers already have a board |

A 5-page cap is worth revisiting if request volume becomes the constraint.

## 3. Teamtailor

**No authentic feed is retained**, so the contract is assembled from three sources of different strength:

| Part | Basis |
| --- | --- |
| `/jobs.rss`, `offset`, `per_page`, 100 by default | Teamtailor's documentation, as recorded in M6g |
| Location, department, role and remote elements | Source and tests of the third-party `ats-scrapers` |
| Job number in the advert address; employers' own domains | Observed: all 9,843 saved UK adverts use `/jobs/<number>-…`, and 6,510 (66%) are on the employer's own domain |

`src/jobwatch/teamtailor.py` is a candidate reader. It is not in `PROVIDERS` or `collect_board`, and a test checks that nothing else uses it.

- **Scope:** a board is one exact host. An advert on any other host is an error.
- **Identity:** the job number, not the `guid` the M6g probe used. The two are cross-checked: one `guid` on two jobs is an error.
- **Pages:** it reads until a page brings nothing new, so an unexpected page size can't cut the list short. This costs one extra request. A feed that ignores the offset is reported as `repeated_page`.
- **Fields:** all locations, countries as written, department, role and description. The whole item is kept, including the remote status and unknown elements, and a stored item reads back to the same posting.
- **Failures:** HTML, truncated XML, a DTD, repeated fields, two versions of one job, or more than 500 jobs reject the whole reading.
- **Absence:** never safe. A missing job is not a closed job.

12 synthetic tests cover this, including one where the M6g probe and the reader agree on the same pages. The exact address rule was not rerun over the saved adverts; the counts above come from an earlier, looser check of the path only.

**Alternatives.** `feedparser` keeps only the last of several locations, accepts a DTD and returns entries from a truncated feed, so it doesn't fit our evidence rules. `ats-scrapers` is useful as documentation, but as a dependency it brings pandas and browser-imitation extras, strips description markup and hides receipts. The standard XML parser, with DTDs refused first as `workday.py` does, needs no new package.

## 4. Which provider next

Independent list of 4,457 large UK employers. 509 have a UK posting in the saved data; 258 of those use a system we collect and 251 don't. An employer counts when a posting carries its website, or its unique legal name.

| System | New employers | Already reached | New, with an early-career title | New, early-career **and** technology | Upkeep |
| --- | ---: | ---: | ---: | ---: | --- |
| Teamtailor | 49 | 2 | 9 | 1 | Low: one documented feed |
| SuccessFactors | 48 | 2 | 22 | 10 | Medium: feed address known only from third-party code; own domains; can be very large |
| Pinpoint | 28 | 1 | 14 | 4 | Low: one JSON response, unverified |
| iCIMS | 21 | 0 | 12 | 5 | High: HTML only |
| Eightfold | 19 | 2 | 14 | 10 | High: undocumented, and some sites refuse ordinary clients |
| Oracle | 17 | 2 | 10 | 4 | High: the response differs by employer |
| Dayforce | 17 | 1 | 5 | 1 | Not examined |
| BambooHR | 15 | 1 | 2 | 1 | Not examined |

- **Overlap is small.** Teamtailor, SuccessFactors and Pinpoint together would add 125 employers, from 258 to 383 of the 509.
- **Technology employers:** among 312 large ones, Teamtailor adds 7, SuccessFactors 5 and Eightfold 5. Among 638 young firms, BambooHR adds 5 and Teamtailor 4, but we already reach 80 of the 99 with any posting.
- **The crawl agrees on breadth.** Of the 74 independent employers, 4 link to Teamtailor, 2 to Pinpoint and 1 to SuccessFactors.
- **Employers' own pages:** only 3 of the 74 sites carry standard `JobPosting` data, so a general reader still doesn't replace provider readers.

**Limits.** Upkeep is judged from third-party code and documentation, not from use. 89% of the large employers have no posting in the saved data, so all counts are lower limits. The technology counts rest on 1 to 10 employers and one snapshot, and titles were judged by the project's own rules.

**Proposed order**

1. **Teamtailor:** live check, then route it. It is built, cheap and broadest.
2. **SuccessFactors:** the next one to build, because it matters most for graduate technology jobs. Its size needs a streaming reader with a hard limit on the 2 GB server.
3. **Pinpoint:** cheap, if its single JSON response is confirmed.
4. **iCIMS and Oracle:** only if the first three leave a gap worth the upkeep.
5. **Eightfold:** not now. It would match SuccessFactors on technology jobs, but we don't work around refusals.

## 5. Live check for approval

Not run. It needs the owner's approval of the exact hosts, which are listed privately.

| | |
| --- | --- |
| **Hosts** | 7: V094 (own domain), V133, V135, V137, V168 and V189 (each site links to its Teamtailor host), and one board with more than 100 jobs, chosen from the saved postings |
| **Requests** | At most 8 per host and 56 in all: robots.txt, the feed until nothing is new, one advert page, and the first feed page again a day later |
| **Limits** | 4 MB per response, 40 MB in all, one request at a time, 2 seconds apart, or longer if robots.txt asks |
| **Client** | The project's own user agent and transport. No browser, no retries |
| **Stop a host** | robots.txt forbids it, any 401, 403, 429 or 503, a challenge page, or a redirect to another host |
| **Stop everything** | Two hosts refuse, or the first two feeds don't match the expected shape |
| **Privacy** | Raw responses stay in the private folder. Only counts and element names are published |

| It settles | If not |
| --- | --- |
| The feed exists on both hosted and own domains | Limit to hosted sites, or stop |
| Field names, and whether descriptions are complete | Correct the reader and its fixtures |
| `offset` and `per_page` work beyond 100 jobs | Mark large boards as partial |
| Job number and `guid` stay the same for a day | Choose the stable one, or stop |
| Adverts stay on the feed's host | Decide how to approve a second host |
| Terms and robots.txt allow this use | Stop |

It can't show that the feed lists every job, so absence stays unsafe afterwards.

## 6. Integration note

**Files**

| Part | Files |
| --- | --- |
| Crawler | `discovery/board_addresses.py`, `discovery/focused.py`, `postgres/focused_discovery.py` and their tests |
| Provider | `teamtailor.py`, `tests/test_teamtailor.py` |
| Evaluation | `docs/ontology/m6/workstreams/acquisition/`, `scrapy_framework_probe.py` (accepts saved sites; its 8 fixture results are unchanged), `tests/test_acquisition_replay.py` |

- **Migrations:** none. The stored HTML projection moves from v2 to v3, because a page can now yield two more kinds of link. Old documents keep v2.
- **Possible conflict:** other branches that edit `focused.py` or the stored link types.
- **Routing Teamtailor later** needs a migration for the provider check on `sources` (number to be agreed at integration), `PROVIDERS` and `from_url`, `collect_board`, the rebuild step in `postgres/collection.py`, and `analysis/retained.py`.

**Tests**

| Suite | Result |
| --- | --- |
| Offline, 59 files | 519 tests, no failures |
| PostgreSQL 17 in disposable containers, 269 tests | No failures. 2 skipped, because they need a cached model |

```sh
python -m pip install -e '.[acquisition,crawler-evaluation,provider-evaluation,analysis,chat-mcp]' pyarrow
PYTHONPATH=src python -m unittest discover -s tests -p 'test_*.py'
scripts/test_postgres.sh

cd docs/ontology/m6/workstreams/acquisition      # SITES is the private folder written by export_captures.py
python replay_engines.py SITES/eval SITES/pilots --out PRIVATE.json --jobs 6
python engine_footprint.py SITES/eval SITES/pilots
python loopback_evidence.py
git archive 8b40136 src | tar -x -C BASE && python replay_rules.py SITES/eval SITES/pilots --base BASE/src
python provider_coverage.py --register GPG.csv --techlist TECH.json --postings UK_DIR --urls URL_DIR
```

Python 3.12, Scrapy 2.20.0, Protego 0.7.0.

## 7. Decisions for the owner

1. Approve the Teamtailor live check in section 5, or change it.
2. Accept keeping the present crawler.
3. Accept SuccessFactors as the next provider to build after Teamtailor.
4. Say who reviews outside careers sites before a scope is widened.
