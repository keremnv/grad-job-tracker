# Workstream A: integration, identity and recovery

Branch `exp/m6g-integration-identity`, started from `8b40136` on 26 December 2026. Local commits only: nothing was pushed, merged or deployed, and no
employer site, model, production host or owner record was used.

| Document | Content |
| --- | --- |
| [MERGE_PLAN.md](integration-identity/MERGE_PLAN.md) | Order and method for #8 to #15, then the workstreams |
| [PRODUCTION_UPGRADE_RUNBOOK.md](integration-identity/PRODUCTION_UPGRADE_RUNBOOK.md) | Upgrade and recovery, for the owner to run |
| [rehearsal-result.json](integration-identity/rehearsal-result.json) | Report of the last rehearsal; synthetic data only |

## Result

- **Identity:** at `8b40136`, 16 cases were lost since the November branch or opened by later stages. They are fixed, with one check for every path in
  the code that starts monitoring.
- **Migration:** a populated version-15 database upgrades to 23 with every existing row, sequence and privilege unchanged. Interrupted upgrades leave it at 15.
- **Recovery:** the upgraded database, and the backup from before the upgrade, both restore exactly.
- **Not shown:** anything on the production host or with real owner rows. The runbook starts with the owner's rehearsal on a real backup.

## What was lost, and the tests that hold it now

Run against `8b40136`, 16 of the 17 tests in `tests/postgres/test_identity_reconciliation.py` do not pass (14 failures, 2 errors). Tests below are in that file unless marked
R (`tests/test_identity_rules.py`) or H (`tests/postgres/test_identity_history.py`).

| Case at `8b40136` | Test |
| --- | --- |
| Activation by the owner ignored a disputed review | `test_crawl_to_refused_activation` |
| A dispute recorded between the check and the activation was missed | `test_dispute_recorded_between_the_check_and_the_activation` |
| Dispute and activation could run at the same time | `test_dispute_waits_for_an_activation_in_progress` |
| A paused source resumed despite a dispute | `test_paused_source_is_not_resumed_against_a_dispute` |
| A dispute against a monitored source was not reported | `test_late_dispute_on_a_monitored_source_is_reported_and_never_pauses_it` |
| Identity and board scope were not checked again at activation | `test_identity_and_scope_are_checked_again_at_activation` |
| A source the owner mapped ignored a dispute | `test_manual_source_needs_no_board_identity_but_respects_a_dispute` |
| A weaker later check erased proof | `test_weaker_result_does_not_replace_proof` |
| The probe overwrote a verified website and region | `test_probe_keeps_the_verified_website_and_scope` |
| A website that does not fit the employer's name counted as proof | `test_name_inconsistent_website_is_not_proof` |
| Staging created a second employer for a known website | `test_verified_website_finds_the_recorded_employer` |
| Two employers with one website were not flagged | `test_employers_sharing_a_website_need_a_review` |
| A careers page on a subdomain was refused as evidence | `test_careers_page_on_a_subdomain_of_the_named_website` |
| A recorded job-board address served as the employer's website | `test_recorded_board_address_is_not_a_website` |
| The SQL cookbook could activate a source staged from discovery, without the identity checks | `test_activation_from_the_sql_cookbook_is_only_for_sources_the_owner_mapped` |
| Activation did not update the employer's watch status | `test_activation_marks_an_unchecked_employer_as_listed` |
| A Greenhouse redirect alone counted as two-way proof | R `test_greenhouse_redirect_needs_a_link_back` |
| Failed checks were never retried or shown to the owner | H, only with the proposal below |

## Decisions

1. **One check for all paths.** `activation_blocks` in `source_registration.py` runs inside the activating transaction, with locks, for automatic, owner and resumed activation. The rules exist once.
2. **Four separate facts.** The dataset review, the board's identity, whether the endpoint works, and monitoring are recorded separately. None implies another. Missing proof
   blocks activation; a recorded contradiction also blocks resuming.
3. **A late dispute never pauses a source.** It appears in the daily report, and its count in the operations log. The owner decides.
4. **The November branch is ported, not merged.** Its crawler has no robots.txt handling or pinned addresses, and its activation code conflicts with the review rules.
5. **`same_website` replaces two comparisons.** The older `site()` treats different owners under one public suffix as the same: 2,678 of 2,716 private
   multi-part suffixes and 4,266 of 5,117 official ones in the Public Suffix List. All 44 watchlist websites compare the same either way.
6. **The history of identity checks is a proposal**, `sql/postgresql/proposals/identity_history.sql`, not a migration. The code uses it only if its tables exist. Without
   it, each unproven board is checked once, as before.
7. **The migration guard now sees running jobs.** `systemctl is-active` reports a running oneshot service as inactive; I confirmed this on a local unit. `migrate_local.sh`
   reads the state instead and covers all scheduled writers. `deploy_release.py` has the same weakness but stays unchanged: it is part of the
   instance's user data, and any edit adds to the instance replacement that Terraform already proposes. The runbook has a manual check.
8. **The SQL cookbook's activation** returns no row for sources staged from discovery or a dataset. An owner with SQL access can still write their own statement.

Rejected: a database trigger for the activation check (it would duplicate the rules in SQL), and automatic pausing on a dispute (it would let an untrusted dataset row stop collection).

## Rehearsal

`rehearse_upgrade.py` fills version 15 using `main`'s own code: 471 rows in 19 tables, with corrections, owner records under invented names, hostile wording, replayed and
conflicting submissions, broken and paged feeds. Then it upgrades, breaks and restores, comparing rows, sequences, definitions and effective privileges.

| Check | Result |
| --- | --- |
| Restore of `main`'s backup by the new code | Exact |
| Upgrade stopped by a failing migration, a lost connection, an edited file or a held table | Version 15 unchanged each time. A held table stops it after 5.2 s |
| Stages #8 to #13 in turn | Only three provider constraints change. No new access for the online roles |
| Each stage's own backup | #8 to #12 leave out 40 to 48 tables while empty, and refuse once one has a row. #13 covers all |
| Old release on the new schema | Everything works except its own backup and the overview of all tables |
| New release on version 15 | Everything works except backup |
| New release after the upgrade | Replays add nothing. Changed, missing and broken feeds give the right states. Read access is still denied to private notes and new tables |
| Scheduler steps with only a release's packages (psycopg 3.2.13) | Exit status 0 |
| Backup at 23, restored on another server | Exact: 68 tables, 51 with rows. Damaged archive and second restore refused |
| Return to the version-15 backup on the same server, by swapping names | Exact. The old release works on it, and lost owner changes can be listed |
| Proposal applied as 0024 | Nothing altered, exact restore with its four tables |
| Six kinds of planted damage | All noticed |

A wrong assumption of mine: I expected the backups of #8 to #12 to be silently incomplete once the new tables held rows. They refuse.

## Tests

Run on commit `247ca7c`, Linux x86-64, Python 3.12, PostgreSQL 17.11, pgvector 0.8.7. Later commits on this branch change only documents.

| Command | Result |
| --- | --- |
| `python -m unittest discover -s tests` | 512 passed (500 at `8b40136`) |
| `scripts/test_postgres.sh`, psycopg 3.2.13 as in production | 293 run: 291 passed, 2 skipped |
| The same tests on five databases in parallel, psycopg 3.3.11 | 293 run: 291 passed, 2 skipped (268 run at `8b40136`) |
| `python -m unittest discover -s infra/aws/tests` | 11 tests passed; two classes could not start, the same as at `8b40136` |
| `rehearse_upgrade.py --work NEW_PRIVATE_DIR --release-python PYTHON` | Exit status 0, no problems, 23 s |
| `rehearse_upgrade.py ... --archive --manifest`, on the synthetic backup | Exit status 0, no problems, 9 s |
| The runbook's database commands, taken from its text, on a disposable server | All worked |

The two skipped tests need a real embedding model. The rehearsal is not part of CI, because it needs the stage commits in the Git history.

## Limitations

- **Synthetic rows and scale.** 471 rows show correctness, not duration. An earlier qualification backed up 467 MB in 26 s and restored it in 37 s, on other hardware.
- **17 of the 48 new tables stayed empty**, so their rows were not restored here; the report lists them.
- **Host steps are untested:** systemd, S3, installers, `pg_hba.conf`, ARM64. `fetch_release.sh` and the installers were only read.
- **Repeating owner changes after a return to a backup is manual.** The audit covers employers, sources, leads, triage, applications, calendar selections and verifications that
  supersede a deadline. Other verifications and agent evidence are listed by time. I rehearsed the listing, not the repetition.
- **Evidence kept from the pilots:** all 23 board and website pairs use one host, so subdomain cases rest on synthetic tests. M6e's "25 of 137" cannot be split further.
- **The suffix list in `employer_seeds.py` is kept by hand** and will miss new suffixes.
- **Two infrastructure test classes could not run**, before or after this work: one needs the AWS CLI archive, the other the Terraform provider registry.
- The comparison with the other workstreams holds for the commits named in the merge plan. They were still changing.

## Needs the owner

Decisions:

- [ ] **One-way evidence.** The November decision lets evidence from the watchlist website count alone; M6e says one-way evidence never activates a source. The code follows the stricter M6e rule, so
      Greenhouse, Workable, SmartRecruiters and Workday boards often need a review.
- [ ] **An official page that redirects to exactly this board.** It is recorded but not counted as proof.
- [ ] **`same_website`.** It accepts subdomains of the named website, where M6b required the exact host.
- [ ] **Adopt the identity history?** If so, give it a migration number. It adds retries, a review queue and owner answers, for four more tables.
- [ ] **#12's failing check:** merge with the explanation, as recommended, or repair the branch.
- [ ] **Protect `main`** before the merges.

Actions only the owner can approve or run:

- [ ] Push this branch and open a pull request.
- [ ] Merge #8 to #15, then the workstreams.
- [ ] Rehearse on a downloaded real backup.
- [ ] The production upgrade, its backups and any recovery.
- [ ] Give the online roles access to the analysis views (`analysis_research_access.sql`). This is separate from the upgrade.
- [ ] Correct "migration 14" in `docs/AWS_PRODUCTION_HANDOVER.md` and `docs/MAINTENANCE_AND_RECOVERY_GUIDE.md`. The deployment record of 29 November says 15.

## Integration note

- **Changed code:** `discovery/` (`employer_seeds`, `board_addresses`, `directory_discovery`, `focused`), `postgres/` (`source_registration`, `endpoints`,
  `auto_activation`, `directory_discovery`, `focused_discovery`, new `identity_history`), `infra/aws/scripts/` (`run_operation.py`, `migrate_local.sh`) and
  `sql/postgresql/operational_queries.sql`.
- **No new migration and no new dependency.** The shared registers, milestone documents and stage branches are unchanged.
- **Conflicts:** two files with `exp/m6g-acquisition-coverage`; the tested resolution is in the merge plan.
- **For later migrations:** `sources`, `discovered_boards`, `employers` and `postings` are busy tables with a 5-second lock limit. Add new tables to
  `schema_contract.ADDITIONS`, or backups will refuse.
