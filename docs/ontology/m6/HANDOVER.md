# Handover: finding employers' job boards (M6d)

For the next agent. 25 December 2026, branch `feat/m6d-discovery-yield`, based on `qualify/m6c-pg17` (`348a88e`). Not merged, not deployed.

**Read in this order:** `AGENTS.md`, this page, then [the decision record](DECISIONS_M6D.md). The record holds every choice, why it was made and what it rests on. Add to it; do not rewrite old entries,
mark them replaced.

## What exists now

Given an employer's name and website, two steps look for its job board. Neither activates anything.

| Step | Code | Result |
| --- | --- | --- |
| 1. Crawl the site, best link first, ranked by keyword rules | `discovery/focused.py`, `run_focused` in `postgres/focused_discovery.py` | 63 of 100 known boards on unseen employers (61 with keywords) |
| 2. Guess the board's address, accept it only if the board links back to the site | `discovery/board_guess.py`, `register_board_guess` in `postgres/source_registration.py` | 147 of 173 unseen employers after two fixes, 127 before them; 72 of the crawler's 90 misses |

Both end in `employer_registrations` and need an accepted review before `route_registration` will route them.

## Rules that must hold

- **A name is never evidence.** A guess says where to look; only the board's own link to the employer's website counts.
- No production change, merge, deployment, activation or schedule change without the owner's explicit instruction. Live requests need an approved limit; the approval for pilot 5 is used up.
- One request per second per host, shared by all workers. Obey robots.txt. Do not retry refusals.
- This repository is public. Employer names from pilots stay outside Git; use the IDs (P, Q, S, T, U).
- No browser on the 2 GB server.

## Not proven

- The wrong-match rate. None of 221 confirmed boards was wrong, but the test list's websites were probably copied from the boards.
- Anything beyond Ashby and Lever, or beyond mostly technology employers hiring in the UK.
- The two steps have been measured separately. Nothing runs them one after the other yet.

## Suggested next steps

1. **Join the steps:** guess first (about 5 requests), crawl only when nothing is confirmed. Not built.
2. **Test on employers whose websites come from an unrelated source,** including non-technology employers. This gives a real wrong-match rate and shows how many employers have a board at all.
3. Greenhouse and Workable guesses. First check that their pages name the employer's website.
4. Collect jobs from employers' own job lists (`own_job_list`); recorded, but nothing reads them.
5. Still open from before: the identity branch (`feat/m2-identity-verification`, needs migration 0024 or later) and [the wider roadmap](../IMPLEMENTATION_STATUS.md).

## Checking the work

- Offline: `PYTHONPATH=src python -m unittest discover -s tests -p 'test_*.py'` (480 pass).
- Database: `scripts/test_postgres.sh`, disposable containers only (268 run, 2 need a real model and are skipped).
- Pilots: `pilot_m6c.py`, `pilot_m6d.py` and `pilot_guess.py` in this folder. They need an approval file and an employer list kept outside Git.
- Raw results are on the owner's machine under `.local-reports/`: `m6c` to `m6f` (pilots 1 to 4) and `m6g` (pilot 5).
