# Consolidated M6g mainline

26 December 2026. Development main is `6dee7c453f38a33d1110a8dfdc9b34e4602f5929`.
Its tree `979858bdedb7bceb9be8bb4b0e80d65518166d86` matches the authorised
integrated head `659bf57382b59468711770b0b54f6673796c2a97`. The [review record](RELEASE_REVIEW.md)
describes the approval basis. These results supersede the pre-merge status in earlier records.
No production change, new agent authority, automatic identity resolution or source activation
follows from development consolidation.

## Merge receipt

The sequence used merge commits. Each step checked remote head and base, the effective
diff against the reviewed patch, hosted checks, GitHub merge preview, both parents and
the resulting tree. Every merge tree matched its reviewed head. Main was fast-forwarded
locally after each remote merge. The first 23 migrations match the prior ledger exactly.

| PR | Approved head | Result on main | Effective files | Ledger |
| --- | --- | --- | ---: | ---: |
| [#8](https://github.com/keremnv/grad-job-tracker/pull/8) | 95edbb0 | 11f0cf1 | 102 | 17 |
| [#9](https://github.com/keremnv/grad-job-tracker/pull/9) | 639543b | 4d1d2e3 | 28 | 18 |
| [#10](https://github.com/keremnv/grad-job-tracker/pull/10) | 8495bd0 | 2d8e3c6 | 24 | 19 |
| [#11](https://github.com/keremnv/grad-job-tracker/pull/11) | a47b951 | 047e4d2 | 33 | 20 |
| [#12](https://github.com/keremnv/grad-job-tracker/pull/12) | 7056c4a | 063cc92 | 36 | 22 |
| [#13](https://github.com/keremnv/grad-job-tracker/pull/13) | 9e4ccfa | 46f1aed | 45 | 23 |
| [#14](https://github.com/keremnv/grad-job-tracker/pull/14) | 3668dc3 | bff8db6 | 11 | 23 |
| [#15](https://github.com/keremnv/grad-job-tracker/pull/15) | 8b40136 | 717eb14 | 11 | 23 |
| [#16](https://github.com/keremnv/grad-job-tracker/pull/16) | 659bf57 | 6dee7c4 | 111 | 24 |

The #13 check paused twice to reconcile the GitHub comparison with the approved diff.
GitHub displayed the 46 files since the common ancestor `81eb7a6`, including the
SmartRecruiters test repair. That file had identical blobs on both sides after #12.
The effective diff was exactly the reviewed 45 files, adding 5,015 lines and deleting
64. The resulting tree matched the expected #13 tree. #16 waited for its actual
pull-request checks, including the [synthetic portfolio demo](https://github.com/keremnv/grad-job-tracker/actions/runs/52026822186).

## Final checks

On the merged main checkout, Python 3.12.14 with the optional dependencies passed
566 offline tests. Base-only ran 566 with 101 optional skips. The archived-data
validator passed, and the installed dependency graph passed `uv pip check --offline`.
The [main base workflow](https://github.com/keremnv/grad-job-tracker/actions/runs/52027077189)
and [main PostgreSQL workflow](https://github.com/keremnv/grad-job-tracker/actions/runs/52027089773)
record the hosted checks. Both passed. The hosted optional suite ran 566 tests with 18 skips and its PostgreSQL
suite ran 303 with three skips. Local PostgreSQL 17.11 with pgvector 0.8.7 ran 303 tests,
301 passed and the two cached-model checks were skipped. Local qualification included
the optional index and provider test dependencies. The hosted PostgreSQL job skipped the
index test because its environment omits that extra.
The hosted portfolio job emitted a Node runtime deprecation warning for the action
versions. The action runtime change is a separate maintenance item.

## Recovery evidence

The 22 December 2026 v15 backup and matching manifest were verified locally. The
owner authorised the full archive including owner records. The initial lock-contention
exercise stopped on its Cartesian product count. The retry used four bounded reads
in the same transaction, preserving the same table locks and the five-second
migration lock timeout. The approved main tree remained byte-identical. The
[rehearsal correction](workstreams/integration-identity/rehearse_upgrade.py) in this
follow-up makes the test reproducible at this scale.

The old archive restored exactly, all four interrupted upgrades preserved v15,
and the staged upgrade reached 0024. The independent restore matched all 43,451
rows in 68 tables including the ledger, with exact schema, security fingerprints
and sequence states. The initial 43,427 rows exclude the ledger. No new online
read privileges were introduced. The full trial took 165.4 seconds on this
machine. Temporary copies and containers were removed and the original pair was
rechecked. Only aggregate results are recorded here.

The trial used the approved tree and a local copy of the lock-test correction.
The historical archive does not establish the present state of the live store.
No owner writes, collector runs or changes of authority were performed on this
archive. The independent synthetic trial on main additionally exercised mixed
releases, the separate grants, the optional 0025 identity proposal and the
return to v15. Its problem list was empty.

## Current scope and roadmap

- Keep the explicit ontology and current layered evidence architecture. 0024
  supports condition availability and applicant modality. The reviewed separate
  grant remains off pending owner approval. Start any future evidence processing
  with current listed priority and review adverts. Preserve version history.
- The existing crawler remains the runtime. Teamtailor first-day evidence covers
  seven hosts, 501 postings and six matching description samples. Use the
  second observation scheduled for 27 December 2026 at 18:30 UTC to assess
  identifier stability. Keep Teamtailor unrouted,
  with no closure inference. SuccessFactors remains the next offline investigation.
- Keep experimental education and ER out of automatic decisions. The education
  review cases need independent labels for alternatives and missing cues.
  Retain the shadow and abstention policy, with no further Jev spending.
- A future release needs the final reviewed application and agent runtime, an
  approved maintenance window, and a fresh backup plus exact restore. Follow the
  [upgrade runbook](workstreams/integration-identity/PRODUCTION_UPGRADE_RUNBOOK.md).
  Actions on sources, grants and deployment remain separate owner decisions.
