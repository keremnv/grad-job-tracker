# M6c live pilot: results

25 December 2026, on `qualify/m6c-pg17`. [Design](PILOT_M6C.md), [runner](pilot_m6c.py). The owner approved 26 employers, 900 requests and $0.50.
Nothing was activated, scheduled or written to production.

**The crawler is safe, cheap and fully traceable, but it does not find enough job boards yet. It found 4 of 11 known boards, all four on the
employer's first page. Fix embedded boards and the missing stopping rule before a larger run.**

## Result

| Measure | Result |
| --- | --- |
| Employers crawled | 22 of 26 |
| Known boards found | 4 of 11 (4 of 12 counting the one that could not be crawled) |
| Employers with any exact ATS board | 6 of 22, 8 boards |
| Boards checked against the employer's site | 7: **2 verified in both directions**, 2 linked one way only, 3 could not be checked |
| Requests | 574 of 900: preflight 55, crawl 498, verification 21 |
| Model | 197 calls, 626,846 input tokens, no failures |
| Model cost | **$0.013** reported by the provider; $0.10 by the conservative estimate that the limit uses |
| Per verified board | 287 requests, $0.007 |
| Request time | median 0.22 s, 95th percentile 0.96 s (crawl) |
| Model call time | median 0.21 s, 95th percentile 0.34 s |
| Time per employer | 26 to 47 s for the 20 that used all 24 requests |
| Downloaded in the crawl | 65 MB |

Small sample: one employer moves recall by 9 points. There was no comparison crawler, so this does not show what Jev adds over simpler ranking.

**What following links added:** boards at two employers, none of them the known one. P03 gave a second board for a separate programme, and P21 gave three
Workday boards on its 10th to 18th pages. P21 was the only employer without a known board where one was found.

## Why known boards were missed

| Employers | Cause |
| --- | --- |
| P02, P08, P12 | The board is loaded by an embed script on the **first page**. For P02 and P08 the script address names the board exactly; for P12 it names only the provider |
| P03 | The site shows its own job list; the known board's name is nowhere in the saved HTML |
| P06, P07, P09 | No ATS name anywhere in the saved HTML. The job list is on the employer's own site or loaded by JavaScript |

Reading the two exact script addresses would give 6 of 11 on these saved pages, without extra requests.

Without a known board: P17 uses a SmartRecruiters widget, P22 links to Eightfold and P26 to Taleo, none of which became candidates. P20 links to a Workday login page
(`/userHome`), which the address parser refuses although the board is in the address.

## Where the requests went

- **187 of 408 chosen links (46%) had a best Jev score below 0.1.** There is no minimum score, so the crawler continues through product and blog
  pages until the 24 requests are gone. 20 of 22 employers used all 24.
- 46 requests followed redirects, and 20 fetched pages were byte-identical to one already fetched for that employer. Language versions and filter
  variants of the same page also used requests.
- Good early-careers pages were reached at many employers, but only ATS boards become candidates, so those pages yield no source.

## Failures

| Employers | What happened | Handling |
| --- | --- | --- |
| P16, P19 | Bot challenge (HTTP 403) | Not retried or worked around |
| P11 | robots.txt asks for 10 s between requests; the plan allows 1 s | Not crawled |
| P24 | No response to robots.txt at two addresses | Not crawled |
| P18 | HTTP 403 on its second page | Host stopped after 3 requests |
| P21 | The Workday host answered robots.txt with HTTP 429 during verification | Boards left unverified |
| P05 | robots.txt redirects from the bare domain to `www`; the pilot's checker does not follow it | Board left one-way only |
| P10 | The Workable page needs JavaScript | Board left unverified |

P23's address was wrong (HTTP 404) and P24's did not respond. Both were changed to the employer's official careers address, as the owner allowed. P23 then worked.

## Safety and evidence

- **Robots:** every page request was allowed by the stored robots.txt of its host, recomputed from the database. The crawler followed no page on a host whose rules it could not read.
- **Transport:** real DNS and TLS worked with the pinned connection. No request left the approved hosts and none came sooner than 1 s after the last one to that host.
- **Evidence:** all 13 checks found zero violations over 498 requests: digests, exact quotes, a scored choice behind every followed link, redirect parents, one
  support per candidate, and no claim that anything is absent.
- **ATS handoff:** all 7 boards were held as `review_required` and routed only after a fixture review in the disposable copy.
- **Monitored data:** sources, postings, versions, events and collection runs were identical before and after.
- **Redirects to a board** (a known gap) did not occur in this sample.

## Before a larger pilot

**Update:** most of items 1 to 5 were addressed the same night. Still open: provider-only widgets as leads, and slower delays when robots.txt asks for them. Item 6 is partly answered. See the [M6d decisions and results](DECISIONS_M6D.md).

1. Record a candidate when a script or frame address names an exact board, with the script tag as evidence. Record a provider-only widget as a lead, not a board.
2. Stop when the best remaining score is low. Choose the limit on these saved pages first, then confirm it on new employers.
3. Accept a Workday login address as pointing to its board.
4. Avoid repeats: skip language and filter variants of pages already read.
5. Follow a same-site robots.txt redirect, and allow a slower delay when robots.txt asks for one.
6. Decide whether an employer's own job list counts as a source. Many large employers have nothing else, and M6c cannot represent it today.

The stored pages, scores and per-employer results are kept outside Git as a database dump.
