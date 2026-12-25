# M6d decision log: finding more recruitment sources

Work on `feat/m6d-discovery-yield`, from `348a88e`. The owner lifted the model and cost approval rule for the night of 24–25 December 2026 and allowed
free choice of experiments. Decisions 20 to 26 followed on 25 December, on the owner's instruction. Still not allowed: production changes, merging, deployment, activation and schedule changes.

## Summary, 25 December 2026

**On employers it had never seen, the crawler now finds the known job board for 63 of 100, starting from the homepage and using about 8 requests each.**

| Pilot | Employers | Known boards found, Jev | Keywords | Requests per employer, Jev | Model cost |
| --- | --- | ---: | ---: | ---: | ---: |
| 1, from careers pages, old code | 22 mixed | 4 of 11 | not run | 22.6 | $0.013 |
| 2, homepage | 29 already monitored | 23 of 29 | 22 | 4.3 | $0.006 |
| 3, homepage | 100 from an independent list | 47 of 100 | 48 | 5.7 | $0.020 |
| 4, homepage, after more fixes | next 100 from that list | **63 of 100** | 61 | 8.5 | $0.031 |

- **Jev adds almost nothing over free keyword scores here.** Pooled over pilots 2 to 4: 133 against 131 of 229; Jev alone succeeded at 4 employers, keywords alone at 2
  (sign test p = 0.69). The targets were board links, not individual graduate jobs, where D1 saw a small, unproven advantage.
- **Confirming ownership:** `crawl_board_match` confirmed 79 of the 86 known boards checked in pilots 2 and 4, with no wrong match. The existing check alone confirmed 54.
- **Who this describes:** employers hiring in the UK that use Ashby or Lever, mostly technology companies. Every known board in pilots 3 and 4 was on one of those two; Greenhouse, Workable and Workday were tested on only a few employers. It says nothing
  about employers with no such board. The list may be out of date, and boards that have since moved count as misses.
- **Totals for pilots 2 to 4:** 2,311 live requests, $0.057 of model use. Nothing activated; monitored tables unchanged.

**Guess-and-check, added later that day (pilot 5):** on 173 more unseen employers, guessing the board's address and requiring a link back confirmed the known board
for **127 in the live run, and 147 once two faults in reading websites were fixed**. It recovers 72 of the 90 boards the crawler missed, including 26 of the 29 hidden by JavaScript.

| # | Decision | Why | Evidence |
| --- | --- | --- | --- |
| 1 | A script or frame address that names an exact board is a candidate, with the tag as its quote | Lost 2 known boards in the first pilot | Known boards on saved pages: 4 to 6 of 11 |
| 2 | Links whose best Jev score is below 0.1 are recorded but not followed (`min_score`) | 46% of links followed scored lower | 0.1 lost no board, 0.15 lost one. Chosen on those same pages, so pilot 2 must confirm it |
| 3 | Language versions and filtered versions of a page already read are skipped | They used up requests | With decision 2: 391 to 220 page requests, no board lost |
| 4 | Workday `/userHome` and `/login` name their career site | P20 was missed | Parser rule, still needs review before routing |
| 5 | An employer's own job list is a separate kind of candidate (`own_job_list`) that can never be routed as a board | Many employers have no board | 4,833 saved pages, 55 employers: all 4 own-site hits were real. Misses not measured; lists loaded by JavaScript are not seen |
| 6 | Pilot 2 starts from the homepage and compares Jev with keyword scores | The first pilot started on careers pages, which hides the value of ranking, and had no comparison | Below |

## Pilot 2, fixed before the first request

- **Sample:** all 29 employers with a monitored board that neither the first pilot nor D1 used. Mostly small technology companies on Ashby, so the
  result does not describe large or non-technology employers. Names stay outside Git; results use Q01 to Q29.
- **Runs:** the crawler as of this commit, first with Jev, then with keyword scores from `pilot_m6c.py`. The second run reuses pages already fetched.
- **Main measure:** known boards found, paired by employer (exact two-sided sign test on the employers where only one of the two succeeds).
- **Also:** requests until the known board, total requests, other boards, own job lists, failures, cost, evidence checks.
- **Limits:** 2,000 requests, $0.50, 24 requests per run, 1 request per second per host, robots.txt obeyed, blocks not retried.

### Pilot 2 result, 25 December 2026

Known boards found: **Jev 23 of 29, keywords 22 of 29** (22 both, 1 Jev only, 6 neither). Requests per employer: Jev 4.3, keywords 3.1, against 22.6 in the first pilot.
18 of 23 boards verified in both directions. Model cost $0.006. All evidence checks clean. 235 live requests including verification.
These employers were already monitored, perhaps because their boards were easy to find, so 79% may be too high for employers in general.

Misses: Q12 and Q19 name the board only in script text; Q28's robots.txt redirects to `www`; Q09's robots.txt forbids its careers pages (correctly not
crawled); Q03 loads its board by JavaScript; Q10 did not respond.

| # | Decision | Why |
| --- | --- | --- |
| 7 | A complete quoted board address inside a script is a candidate, with the address as its quote | Q12 and Q19. Addresses built from variables are ignored |
| 8 | A robots.txt redirect is followed only to the robots.txt of another approved host | RFC 9309 asks for it; Q28, and 4 of 5 one-way verifications |
| 9 | Pilot 3 uses an independent list | Removes the bias above |

## Pilot 3, fixed before the first request

- **Sample:** 100 employers in fixed hash order from the third-party job-posting dataset registered in M6a: UK postings, a website, and a posting address that names a board.
  Nobody chose them for this project. The dataset may be out of date, so some boards will have moved; those count as misses.
- **Runs and measures:** as pilot 2, with decisions 7 and 8 added. IDs S001 to S100.
- **Limits:** 3,000 requests, $0.60.

### Pilot 3 result, 25 December 2026

Known boards found: **Jev 47 of 100, keywords 48 of 100** (46 both, 1 Jev only, 2 keywords only). So pilot 2's 79% was flattering, as feared.
Requests per employer: Jev 5.7, keywords 5.0; 608 sent in all. Model cost $0.020. All evidence checks clean.

Misses under Jev (53): 13 read the careers page but the board loads by JavaScript; 12 saw no careers link; 11 robots.txt refused, unreachable or redirected
elsewhere; 6 saw a careers link but did not read it; 6 had the board address in the page source in a form not read; 5 first page refused or too large.

| # | Decision | Why |
| --- | --- | --- |
| 10 | Careers-looking links get their own limit of 24, apart from the 72 ordinary links | The careers link was at position 73 to 178 for about 11 employers |
| 11 | A complete quoted board address anywhere in the source is a candidate, including attributes and escaped page data | All 6 of the hidden addresses. Replaces the script-only rule 7 |
| 12 | Page limit raised from 2 MB to 4 MB; the 16 MB run limit is unchanged | 3 pages were cut off |
| 13 | Operators should approve `careers.` and `jobs.` hosts beside the website | Several employers keep vacancies there. No code change: a plan already allows 4 hosts, and the crawler still never widens them itself |
| 14 | HTTP 403 on robots.txt still means do not crawl | The standard would allow it, but a refusal is respected here. Cost: 6 of 100 employers |
| 15 | *Replaced by decision 21.* No guessing of board names from employer names | It would find more, but breaks the rule that identity is never inferred from a name |

An investor's page also listed boards of companies it owns (S075). Candidates are not proof of identity; review and two-way verification stay necessary.

## Pilot 4, fixed before the first request

Decisions 10 to 13 were made from pilot 3's pages, so they need new employers.

- **Sample:** the next 100 employers in the same hash order and dataset, IDs T001 to T100, with the `careers.` and `jobs.` hosts approved.
- **Runs, measures and limits:** as pilot 3. Main question: is recall above pilot 3's 47%? Second: Jev against keywords, also pooled over pilots 2 to 4.

### Pilot 4 result, 25 December 2026

Known boards found: **Jev 63 of 100, keywords 61 of 100** (61 both, 2 Jev only). With pilot 3 the difference is 16 points on separate random samples of one list
(two-sided p about 0.02), and the approved hosts also changed, so the gain belongs to decisions 10 to 13 together.

Misses (37): 16 read a careers page whose board loads by JavaScript; 6 had the address in the source (5 of them Ashby application forms, now read: 68 of 100 on the saved
pages, not repeated live); 5 robots.txt; 4 no careers link; 4 first page refused; 2 careers link not read.

**Departures from the design:**
- The model limit was raised from $0.60 to $1.20 after 89 employers. It counts a deliberately high estimate; real cost was $0.031. All 100 planned employers were then run.
- **The first verification of pilot 4 broke the limit of 1 request per second per host.** It ran 8 employers in parallel, and they share Ashby's and Lever's hosts. No host refused or
  throttled it. A lock shared by all workers now enforces the limit, and the recheck used it.
- The evidence check flagged 2 requests as too close: 0.946 and 0.949 s after the previous response was saved, against a check at 0.95 s. The delay had started before saving; it
  now starts after. All other checks were clean in all pilots.

| # | Decision | Why |
| --- | --- | --- |
| 16 | An Ashby application form address names its board | 5 employers in pilot 4 |
| 17 | The identity checker reads 2 MB of a page instead of 512 KB | Lever puts the employer's link after long job lists. With this, 38 of 67 verified instead of 34 |
| 18 | `crawl_board_match`: the board must link back to the very site that was crawled | Confirms 56 of 63 known boards in pilot 4. It also separates boards of other companies: T031's site names two, and the older check calls both verified because each links to its own owner |
| 19 | No migration, no new activation path | The match is read-only; review is still required before routing |

## Decisions of the owner, 25 December 2026, after pilot 4

The owner cannot add compute, so there will be no browser on the server. They accepted keyword ranking and chose guess-and-check for boards that load by JavaScript.

| # | Decision | Why |
| --- | --- | --- |
| 20 | Keyword rules are the default ranking (`KeywordScorer`); Jev stays available when a client is passed to `run_focused` | Same yield as Jev at no cost. Receipts now name the scorer that really ran |
| 21 | Board addresses may be guessed from an employer's name and website (`board_guess.py`). Replaces decision 15 | 27 of the 29 boards hidden by JavaScript have a name that can be made this way, 79 of all 90 misses. The rule behind decision 15 stands: a name is never evidence |
| 22 | A guess counts only when the board's own page links to the employer's website | That link is set by whoever runs the board. Another company of the same name fails the test |
| 23 | A confirmed guess is registered as an `agent` claim with the link as its quote, and needs review before routing | Uses the existing path, no migration. `agent` rows were routable without review, so guesses are now gated like crawl candidates |
| 24 | Keyword rules match whole words and include common German, French, Dutch and Spanish careers words | `intern` also matched "internal" and "international": 55 of 575 top-ranked links. On the saved pages of 229 employers the old and new rules both find 143 known boards, in 1,344 and 1,334 requests |

Alternatives not chosen now: reading script files as text (never saved, so untested), a browser on the owner's laptop for what remains, and GitHub Actions (free for a public repository, but its logs are public and it adds a second place where jobs run).

## Pilot 5, fixed before the first request

- **Question:** how many known boards does guess-and-check confirm, and how often does it confirm a wrong one?
- **Sample:** the 90 employers whose board the Jev run missed in pilots 3 and 4 (S and T), and the 173 employers of the same list never used before (U001 to U173). The rules were made
  while looking at S and T, so **U is the fair test**; S and T show what is recovered.
- **Runs:** `pilot_guess.py`, every guess at Ashby and Lever, also after a confirmation, so that wrong matches can be counted. No model, no database, no employer site is contacted.
- **Main measure:** share of U whose known board is confirmed. **Second:** confirmed boards that are not the known one, each checked by hand.
- **Limits:** 2,000 requests, of which 7 were used to learn how the two sites answer; one request per second per host; a host that refuses is not asked again.
- **Limits of the sample:** every known board is on Ashby or Lever, so this cannot say how often an employer picked at random would be found. Names in the list may partly come from
  the boards themselves, so the result from the website's name alone is reported too.

### Pilot 5 result, 25 December 2026

| | Live run, as designed | Saved pages re-read after decisions 25 and 26 |
| --- | ---: | ---: |
| **U, never used before: known board confirmed** | **127 of 173 (73%)** | **147 of 173 (85%)** |
| U, from the website's name alone | 105 | 124 |
| S and T, missed by the crawler: known board confirmed | 69 of 90 | 72 of 90 |

- **Not confirmed in U (26):** 15 have a name the rules do not produce; 11 boards no longer exist (404), so the list is out of date there.
- **Crawler and guessing together on S and T:** 110 + 72 = 182 of 200. The rules were made while looking at these employers, so U is the better guide.
- **Recovered misses by cause:** JavaScript 26 of 29, no careers link 13 of 16, robots.txt 12 of 16, address present but unread 9 of 12, careers link unread 6 of 8, first page refused 6 of 9.
- **Wrong matches: none among 221 confirmed boards.** Two were not in the list and belong to the same employers (U026, U050). Ten guesses found a board naming another website and were
  refused: mostly other companies of the same name, but S017 and U060 look like the same group on another domain, so the test can also refuse a right board.
- **Requests:** 1,911 of 2,000, with 7 for the first look and 56 to ask again where the answer was unclear. Closest two requests to one host: 1.2 s. No refusals. 20 Lever requests failed in
  transit; all were answered on the second try. Stopping at the first match would need about 5 requests per employer instead of 7.

**What this does not show**
- **The wrong-match rate is not independently proven.** The list has websites only for providers whose boards publish one, so its website column was probably copied from the boards. Agreement
  between the two is then expected. The independent evidence is smaller: of 38 monitored Ashby and Lever boards with a separately recorded website, the rules produce 37 names, and all
  26 with a recorded board website link to the right employer. Those boards were already accepted once, which also favours them.
- The 147 comes from re-reading pages after seeing the failures. It has not been repeated on new employers.
- Every employer here has an Ashby or Lever board. How often an employer picked at random would be found is unknown. Greenhouse, Workable, Workday and Lever's EU site are not guessed.

| # | Decision | Why |
| --- | --- | --- |
| 25 | Hosts are compared as whole domains when skipping social and job-board sites | `x.com` was matched inside any host that ends that way, such as an invented `acmebox.com`, so companies whose name ends in x were refused (6 in pilot 5). The fault was in the existing identity checker and affected the crawler's ownership check too |
| 26 | A website given as `http://` or without a scheme is read as `https://` | Many Lever boards still link that way and were reported as naming no website. Only https is ever fetched |

## Settled

- **Keyword ranking is the default** (decision 20).
- **No browser on the server** (owner: no more compute). Guessing covers most of that gap.

## For the owner to decide

1. **May `same_site` replace manual review for routing?** Not yet recommended: see the limits of pilot 5. A test on employers whose websites come from an unrelated source would settle it.

## Changed later

[M6e](DECISIONS_M6E.md) puts crawling, board checks and guessing into one run. Decision 22's "confirmed" is one-way evidence (31), 23 is replaced by stored pages (30), and the website
comparison in 18 now uses registered domains (32). `pilot_guess.py`, `register_board_guess` and `crawl_board_match` remain at `43d8f6b`.

## Known limits

- Boards listed in an investor's or customer's page become candidates; only review or decision 18 stops them.
- A guess is recorded as an `agent` claim with the page's digest and quote; the page itself is not stored.
- `own_job_list` is recorded but nothing collects jobs from it yet. It appeared at 4 of the 229 employers.
- The keyword run reuses pages fetched moments earlier, so it had the same chances but was not timed.
- The production host, real owner rows and the identity-branch merge remain as described in the M6c report.
