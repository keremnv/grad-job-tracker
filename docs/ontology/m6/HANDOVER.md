# Handover: finding employers' job boards (M6e)

For the next agent. 25 December 2026, branch `feat/m6e-unified-discovery`, based on `feat/m6d-discovery-yield` (`43d8f6b`). Not merged, not deployed.

**Read in this order:** `AGENTS.md`, this page, [decisions 27 to 42](DECISIONS_M6E.md) with their status, then the [assessment](ASSESSMENT_M6E.md) for priorities. Background: [M6d decisions and pilots](DECISIONS_M6D.md).
Add to the records; do not rewrite old entries, mark them replaced.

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

**The live evaluation** is ready and waits for approval: [protocol](INDEPENDENT_EVALUATION.md), `eval_live.py`. After approval, write the approval file, then `start`, `run`, `report`, and judge `judge.json` by hand. It decides which job system to add next
and whether routing without review can be proposed. The runner was tested end to end with invented sites only.

Then follow the order in the [assessment](ASSESSMENT_M6E.md).

## Not proven

- Coverage and wrong matches on new employers. Offline, 64 of 64 boards naming the same website were right.
- That one run finds as much live as on saved pages.
- Only Ashby and Lever board pages are read. Greenhouse, Workable, SmartRecruiters and Workday boards can be `site_only` at best.

## Checking the work

- Offline: `PYTHONPATH=src python -m unittest discover -s tests -p 'test_*.py'` (483 pass).
- Database: `scripts/test_postgres.sh`, disposable containers only (268 run, 2 need a real model and are skipped).
- Offline evaluation: `eval_independent.py`. Pilots 1 to 4: `pilot_m6c.py`, `pilot_m6d.py`; pilot 5: `pilot_guess.py` at `43d8f6b`.
- Private results on the owner's machine under `.local-reports/`: `m6c` to `m6g` (pilots 1 to 5), `m6h` (offline evaluation, advert counts, replay), `m6i` (sample for the live evaluation).
