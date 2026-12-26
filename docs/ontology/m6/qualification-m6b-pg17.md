# M6b qualification on PostgreSQL 17

24 December 2026 · Base commit `8645b20` · Branch `qualify/m6b-pg17`

**M6b passes after four corrections. Do not import into production yet:** the M6a backup blocker is unchanged. The base commit passed every
existing test; the four defects came from real data and from reading the activation path.

Environment: PostgreSQL 17.11, pgvector 0.8.7, Python 3.13.12, psycopg 3.3.10. No production change, live collection, deployment, model call or
source activation. All job pages, identity checks and reviews were fixtures on a disposable copy without networking.

## Test suites

| Check | Base commit | After corrections |
| --- | --- | --- |
| Offline suite | 444 of 444 | 446 of 446 |
| PostgreSQL suite | 261 run: 259 passed, 2 skipped | 263 run: 261 passed, 2 skipped |
| `rehearse_sql.py`, 22 migrations, 12 rejection checks | pass | pass |

The two skips are the opt-in real-model tests. The base run used `scripts/test_postgres.sh`; the corrected run used the same script and image build,
split by test module over four containers. Final image: `sha256:b79ece07daba3eefae69b7a34c207907325e3dae47edd3a6b86f3433e9025277`.

### Corrections

Each has a test that fails on `8645b20`.

1. **Dataset rows could not reach the main monitored Workday site.** The dataset lower-cases career-site names, and the router treated the different
   spelling as a scope conflict. All 126 dataset postings for the largest of the four monitored Workday sites were refused, so its lead plan was empty.
   A registered source now fixes the spelling, and nothing is rewritten. Two unregistered spellings still conflict.
2. **Stale leads could fail a healthy collection.** Unavailable lead pages counted towards the limit that rejects a whole Workday run, and extra
   leads also raised that limit. The limit now covers sitemap pages only; failed leads are reported as `dataset_leads_failed`. HTTP 429 and bot
   challenges still stop the run.
3. **Switching between sitemap and dataset links looked like a job change.** The two differ in site spelling (14 of 28 postings found in both), which
   would have recorded false "changed" events. Comparison now ignores the locale and the spelling of the site name.
4. **A dispute after staging did not stop automatic activation.** Reviews were checked when a board was staged, but not again before it went live.
   Activation is now refused if a review is disputed, rejected or points to another employer.

## Routing the M6a snapshot

[`rehearsal_m6b.py`](rehearsal_m6b.py) rebuilt the qualified M6a snapshot from the same four files (10,274 registrations, all matching their source
rows) on the restored public tables, then routed it. A separate set of 3,000 real postings (2,000 Workday, 1,000 SmartRecruiters) was added because the
M6a sample has no postings from those two systems.

| Registrations | Total | Routed | No board address | Scope conflict |
| --- | ---: | ---: | ---: | ---: |
| ATS inventory | 3,000 | 2,984 | 3 | 13 |
| Stapply postings | 3,000 | 1,929 | 1,071 | 0 |
| Gender pay gap | 3,000 | 0 | 3,000 | 0 |
| GOV.UK organisations | 1,274 | 0 | 1,274 | 0 |
| **M6a snapshot** | **10,274** | **4,913** | **5,348** | **13** |
| Added Workday and SmartRecruiters postings | 3,000 | 3,000 | 0 | 0 |

**Distinct boards:**

| Provider | Region | M6a snapshot | With added postings |
| --- | --- | ---: | ---: |
| Greenhouse | global | 801 | 801 |
| Greenhouse | EU | 89 | 89 |
| Ashby | global | 654 | 654 |
| Lever | global | 249 | 249 |
| Lever | EU | 21 | 21 |
| Workable | global | 406 | 406 |
| Workday | global | 453 | 946 |
| SmartRecruiters | global | 979 | 1,279 |
| **Total** | | **3,652** | **4,445** |
| Already a source | | 31 | 34 |

**No board address (5,348):** 4,274 pay gap and GOV.UK rows, which contain none; 857 Workable short links, which omit the account; 208 Greenhouse jobs
on the employer's own site; 6 links containing `#`, which M6a drops; 3 Ashby names containing a space, which the adapter does not accept.

**Scope conflicts (13):** all are Greenhouse boards that the inventory lists as global while the real job link is EU. **Order matters:** routing the
inventory first gives the board the wrong region and refuses 26 correct postings instead. In the full files this affects 178 boards. Route postings before
the inventory.

| Requirement | Result |
| --- | --- |
| Idempotency | Two workers routed every row at once, in opposite order: each row was linked once. A full replay changed no link, count or board content |
| Evidence traceability | A separately written parser followed every row to its source on 7 points (address, region, spelling, retained URL, digest, provenance, policy). No mismatch, and no usable address was missed |
| Preservation | Registration evidence, sources, runs, postings, versions and events were unchanged by routing. Only boards and links were added |

## Frozen Workday lead plans

- **Selection:** 537 of 946 Workday boards had leads, 1,894 in total. Every plan had at most 50 distinct jobs, exact registered URLs, and early-career titles first.
- **Monitored sites:** the four plans held 0, 4, 10 and 50 leads. Before correction 1, the last was 0.
- **Frozen:** a new registration added after the run started did not change its plan, but did appear in the next one.
- **Published once with fixture pages:** 60 sitemap jobs and 50 leads, of which 48 were not in the sitemap: 24 published, 12 failed, 12 gone. All 24 trace to
  a registration. Nothing was marked closed, and no false change events were recorded.
- **Tampering:** a lead whose registration was not in the plan was refused.

## Activation gates

All 4,411 routed boards without a source were given fixture "verified" checks, with the caps lifted so they could not hide a gate.

| Situation | Result |
| --- | --- |
| Routed only | Not considered |
| Verified, no review | 0 staged: 2,184 need a review, 2,222 use a provider excluded from automatic activation, 5 match an existing employer by name only |
| Review accepted, employer website unknown or different | Refused |
| Review accepted for one employer, another expected | Refused |
| Review and website agree | Candidate only, never monitored |
| Disputed or rejected review, before or after staging | Refused |

The number of monitored sources stayed at 60 throughout.

## Coverage compared with the feasibility report

Both use the same 880 priority names and the same postings, offline. The stored classification differs from the published one by one name
(201 instead of 202).

| Feasibility route | Names | Routed from a job link | Board known only by matching names | Neither |
| --- | ---: | ---: | ---: | ---: |
| Ready: Greenhouse, Ashby, Lever, Workable | 201 | 115 | 81 | 5 |
| Ready: Workday | 160 | 153 | 6 | 1 |
| Greenhouse on the employer's own site | 18 | 1 | 16 | 1 |
| Supported system, board not identified | 60 | 0 | 1 | 59 |
| New adapter needed | 424 | 73 | 0 | 351 |
| No board or job link | 17 | 0 | 0 | 17 |
| **Total** | **880** | **342** | **104** | **434** |

- **M6b reaches 342 names against 361 "ready" before.** It gains 73 through SmartRecruiters and does not count 87 that depended on matching a company name
  to a board, mostly on Workable. Their boards are registered from the inventory, but nothing links them to the posting's employer.
- **By employer:** 311 of about 780, against 332. SmartRecruiters adds 59; the report predicted 60.
- **Job links with a readable board match the report:** Greenhouse 83.6% (82.5%), Ashby 99.9% (100%), Lever, Workday and SmartRecruiters 100%, Workable 0%.
- "Routed" still means a valid address, not a working or verified board.

## Before a production import

1. **Blocker, unchanged: backups fail once any registration exists.** `database_backup.fingerprint` still raises `Ontology records exist; legacy-only
   import/reconciliation is not supported`. Its table list must now also cover 0022. See the [M6a report](qualification-pg17.md).
2. **Routing leads to live requests.** Routed Greenhouse, Ashby and Lever boards join the queue of the existing scheduled board check. It has request
   limits, but newly added boards are favoured. Decide this before importing.
3. **Linked boards need a review before automatic activation.** That includes boards the directory search already knew. Reviews are per row, so grouping comes first.
4. **Lower-case Workday names need a live check.** 3,010 of 5,329 inventory sites and 67% of Workday postings are entirely lower-case. Whether Workday accepts
   that spelling was not tested; the endpoint check should catch it before activation.
5. **Repeated imports weaken lead plans.** Old early-career rows outrank newer ones, and only 500 rows are considered. Fix this with M6a's refresh duplication.
6. **Six of the 82 existing employers have a careers URL on a job-board host,** so they can never match an official site until it is corrected.
7. **Not tested:** live SmartRecruiters or Workday responses, and preservation of real owner rows, which the restore leaves empty.

The identity branch is covered in [IDENTITY_RECONCILIATION.md](IDENTITY_RECONCILIATION.md).

## Reproduce

Run the suites and `rehearse_sql.py` as in the [M6a report](qualification-pg17.md#reproduce), then:

```sh
W=PRIVATE_DIR   # short path: it holds a Unix socket
python docs/ontology/m6/rehearsal.py --work $W restore BACKUP.dump MANIFEST.json
python docs/ontology/m6/rehearsal_m6b.py --work $W SNAPSHOTS.json
docker rm -fv jobwatch-m6-rehearsal
```

Snapshots, the added postings and the full report stay outside Git.
