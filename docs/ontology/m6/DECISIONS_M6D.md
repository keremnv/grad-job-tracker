# M6d decision log: finding more recruitment sources

Work on `feat/m6d-discovery-yield`, from `348a88e`. The owner lifted the model and cost approval rule for the night of 24–25 December 2026 and allowed
free choice of experiments. Still not allowed: production changes, merging, deployment, activation and schedule changes.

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
| 15 | No guessing of board names from employer names | It would find more, but breaks the rule that identity is never inferred from a name |

An investor's page also listed boards of companies it owns (S075). Candidates are not proof of identity; review and two-way verification stay necessary.

## Pilot 4, fixed before the first request

Decisions 10 to 13 were made from pilot 3's pages, so they need new employers.

- **Sample:** the next 100 employers in the same hash order and dataset, IDs T001 to T100, with the `careers.` and `jobs.` hosts approved.
- **Runs, measures and limits:** as pilot 3. Main question: is recall above pilot 3's 47%? Second: Jev against keywords, also pooled over pilots 2 to 4.
