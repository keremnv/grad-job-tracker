# M6c live pilot: design

24 December 2026. **Approved and run on 25 December 2026: [results](pilot-m6c-results.md).** The text below is the design as approved.
It measures the integrated crawler; it is not a comparison with upstream JevCrawl. Runner: [`pilot_m6c.py`](pilot_m6c.py).

## Sample: 26 employers

| Group | Employers | Why |
| --- | ---: | --- |
| Known board | 12 | Monitored Ashby (5), Greenhouse (3) and Workable (4) employers. The right answer is known, so this gives a real recall figure |
| Curated, no board | 6 | Tracked employers without a monitored source |
| Other sectors | 8 | Energy, consumer goods, retail, rail, engineering, pharmaceuticals and public science |

The first two groups were drawn by a fixed hash order, leaving out the 13 employers of D1 pilot B and first pages hosted by a job board. The third
was chosen by hand and its addresses are unchecked. The list, with names, stays outside Git because some names are not public in this repository;
results use P01 to P26. With 12 known boards, one employer moves recall by 8 points, so read it as a rough figure.

## Stages and limits

| Stage | What it does | Limit per employer | Most possible |
| --- | --- | ---: | ---: |
| 1. Preflight | robots.txt and first page. No model | 4 requests | 104 |
| 2. Crawl | The integrated Jev-guided crawler, default plan | 24 requests, 24 model calls, $0.05 | 624 |
| 3. Verify | Hands ATS links to M6b, then checks up to 2 boards against the employer's own site | 8 requests per board | 416 |

- **Overall limits requested: 900 requests and $0.50 of model use.** All stages share them. Each employer's worst case is reserved before it starts,
  and an employer that no longer fits is not started.
- **Expected use:** about 700 requests and under $0.10. In the offline replay an employer averaged 19 crawl requests, 7 model calls and 75 kB of questions.
- **Model:** `typesafe/jev-1.16-20261216` through OpenRouter. It receives only public page titles, link text, nearby text and addresses without queries.
- **Manners:** one request per second per host, one worker per employer, robots.txt obeyed in every stage, no browser, no retries.
- **Stop after preflight** if more than a third of employers cannot be crawled. Correct addresses or rules offline first; do not spend model budget.

## Measures

| Question | Measure |
| --- | --- |
| Sources discovered | Employers with an exact ATS board; **verified** only if the board and the employer's site link to each other |
| Recall | Known boards found again, out of 12 |
| Cost | Requests, bytes, model calls, tokens, provider-reported and conservative cost, each per verified board |
| Speed | Median and 95th percentile for requests and model calls; seconds per employer |
| Failures | Robots refusals, HTTP errors, blocks, size limits, unreadable pages, model failures, redirects to a board that are not recorded |
| Evidence | 13 checks recomputed from stored rows; every count must be zero |

## Safety

Results go to a disposable database whose container has no network. Registration reviews there are fixtures. Nothing is staged, activated or scheduled,
and the report compares the monitored tables with the state before the pilot. The approval file names the approver, the limits and the
SHA-256 of the employer list, so a changed list is refused.
