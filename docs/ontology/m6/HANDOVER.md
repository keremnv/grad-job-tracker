# Handover: finding employers' job boards (M6e)

For the next agent. 25 December 2026, branch `feat/m6e-unified-discovery`, based on `feat/m6d-discovery-yield` (`43d8f6b`). Not merged, not deployed.

**Read in this order:** `AGENTS.md`, this page, [decisions 27 to 49](DECISIONS_M6E.md) with their status, then the [assessment](ASSESSMENT_M6E.md) for priorities. Background: [M6d decisions and pilots](DECISIONS_M6D.md).
Add to the records; do not rewrite old entries, mark them replaced.

**26 December: read [M6f decisions](DECISIONS_M6F.md) and [consolidation sequence](CONSOLIDATION_M6F.md) next.** The first draft PR is open; main remains unchanged. The guarded Scrapy probe is experimental only; the M6e crawler remains the runtime baseline. Ontology objectives are retained; unused relations are reviewed after integrated evaluation.

**26 December — M6g follow-up:** [offline readiness and review stack](OFFLINE_READINESS_M6G.md), [four independent agent workstreams](AGENT_HANDOFF_M6G.md), [Teamtailor RSS probe](TEAMTAILOR_RSS_PROBE.md), and [semantic competency cases](SEMANTIC_COMPETENCY_M6G.md). This follow-up records new offline work; previous reports remain historical. No production or live approval.

**26 December — integrated continuation.** See [current qualification and decisions](INTEGRATED_M6G.md).
The four workstreams are now incorporated. The earlier open questions and test counts below
describe M6e. Retain manual review, use the existing crawler, and prioritise offline SuccessFactors
qualification after the Teamtailor checks. The next owner input is the private blinded review.

**Qualification update.** [M6g qualification](QUALIFICATION_M6G.md) supersedes the v23
checkpoint. Review the stack with the #12 repair and packaged 0024. The private review and
Teamtailor scope are ready. Separate production approval and real owner-data rehearsal remain open.

**Hosted checks and Teamtailor.** See [release review](RELEASE_REVIEW.md) for
the current merge sequence and the first live results. The second observation
is limited to the approved experiment. Keep the review files private.

**Consolidated mainline.** The [M6g receipt](MAINLINE_M6G.md) supersedes the
earlier milestones below. PRs #8–#16 are merged. The full owner-record rehearsal
passed locally. Keep the existing crawler, the stricter identity gates and
experimental providers outside activation. The next development work is provider
qualification and independent review.

## What exists now

One bounded run per employer, `run_focused` with a plan from `discovery_plan` (`postgres/focused_discovery.py`):

1. Read boards already on file that may be this employer's (`listed_boards`).
2. Crawl the employer's site, best link first by keyword rules, and read the board page of each Ashby or Lever board it names.
3. Only if the site named no board, and only with `guess=True`: try likely board names.

Every page is stored with exact quotes. `board_evidence` then says, for each board, what is proven in which direction:

| Verdict | Site names board | Board names site | Use |
| --- | --- | --- | --- |
| `both_ways` | yes | yes | Strongest. After review and routing, `record_board_evidence` can store it as the identity result |
| `site_only` | yes | not read, or no website given | Review |
| `board_only` | no | yes | One-way claim: review, never automatic |
| `conflict`, `other_site` | yes, no | another website | Ask: often the same group on a second domain |

`register_crawl_candidate` turns a finding into a registration. An accepted review is needed before `route_registration`. Nothing activates.

## Rules that must hold

- **A name is never evidence.** It only says where to look.
- One-way evidence never activates a source (owner, 29 November).
- No production change, merge, deployment, activation or schedule change without the owner's explicit instruction. **Live requests need a new approval; none is open.**
- Share one `HostPacer` between all runs in a process. Obey robots.txt. Do not retry refusals.
- This repository is public. Employer names from pilots and evaluations stay outside Git; use the IDs.
- No browser on the 2 GB server.

## Next step

The live evaluation is done: [results](INDEPENDENT_EVALUATION.md#part-2-results). Discovery works where we can read the board (18 of 19 at Ashby and Lever, no wrong match), but only 3% of random large employers have a board we handle.

The owner has open choices: Teamtailor as the next provider, routing `both_ways` without review, and splitting this chain into pull requests for `main`. See proposals 38 to 42 and 49 in the [decisions](DECISIONS_M6E.md) and the order in the
[assessment](ASSESSMENT_M6E.md).

## Not proven

- Recall after the fixes that followed the live test (decisions 46 and 47); only checked on stored pages and on the affected sites.
- A wrong-match rate below about 14%: 23 of 23 live is a small sample.
- Only Ashby and Lever board pages are read. Greenhouse, Workable, SmartRecruiters and Workday boards can be `site_only` at best.

## Checking the work

- Offline: `PYTHONPATH=src python -m unittest discover -s tests -p 'test_*.py'` (488 pass).
- Database: `scripts/test_postgres.sh`, disposable containers only (268 run, 2 need a real model and are skipped).
- Offline evaluation: `eval_independent.py`. Pilots 1 to 4: `pilot_m6c.py`, `pilot_m6d.py`; pilot 5: `pilot_guess.py` at `43d8f6b`.
- Private results on the owner's machine under `.local-reports/`: `m6c` to `m6g` (pilots 1 to 5), `m6h` (offline evaluation, advert counts, replay), `m6i` and `m6j` (live evaluation, with database dumps).
