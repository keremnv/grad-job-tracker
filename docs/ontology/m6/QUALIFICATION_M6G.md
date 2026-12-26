# M6g qualification and merge review

26 December 2026. The owner approved the integrated development direction and preparation of
0024. The following sequence is ready for review. Push, mainline merge, live collection, access
changes and deployment each need separate authority. The [integrated record](INTEGRATED_M6G.md)
describes the previous v23 checkpoint. This update supersedes its proposed migration order,
the seven-view grant and the release ceiling.

**Later review.** See [hosted verification and the approval sequence](RELEASE_REVIEW.md).
These supersede the local-only CI snapshot and add the bounded Teamtailor trial.

## Development sequence

Reference code `778eda30ec4bf12586cd86ae3c7c1231d51d767a` plus this documentation update.
The local origin/main snapshot is `efe7c01`. Local main is `79b13ae`, one README commit behind.
All nine simulated merges produced the exact intended trees. The owner-local review folder holds
one binary-capable patch and file list per increment, the cumulative patch, and a manifest with
full refs, tree IDs and patch hashes. No private evidence belongs in a PR. The 23 prior migrations are unchanged.

| Order | Reviewed head | Effective files | Base suite run / skipped | Ledger |
| --- | --- | ---: | ---: | ---: |
| #8 | 95edbb0 | 102 | 382 / 14 | 17 |
| #9 | 639543b | 28 | 394 / 26 | 18 |
| #10 | 8495bd0 | 24 | 406 / 38 | 19 |
| #11 | a47b951 | 33 | 429 / 61 | 20 |
| #12 | 7056c4a, repair on 81eb7a6 | 36 | 447 / 62 | 22 |
| #13 | 9e4ccfa | 45 | 488 / 65 | 23 |
| #14 | 3668dc3 | 11 | 489 / 66 | 23 |
| #15 | 8b40136 | 11 | 500 / 77 | 23 |
| Integrated follow-up | feat/m6g-integrated, pin reviewed SHA | see final manifest | 565 / 100 | 24 |

Each archived tree passed the local base suite with `PYTHONPATH=src python -S -m unittest discover -s tests`.
The local #12 branch removes the unconditional optional analysis dependency in the
SmartRecruiters test. The effective #13 diff starts from the repair. Its tree remains
`6db81f8cb87f6b9258410f6fb502a281ade2b235`. Historical whitespace warnings in the
full stack predate #15, including a generated schema and migration 0020. The integrated
diff from #15 passes `git diff --check`. Preserve old migration bytes.

The recorded [full-chain run](OFFLINE_READINESS_M6G.md) is a historical CI snapshot.
Current hosted checks and remote refs are unverified under the no-live-requests instruction.
Local tests used the cached PostgreSQL image. The local archived-data validation passed. Hosted CI still needs to check installation,
the ordinary workflow and the explicitly dispatched PG suite.
The base install has no mandatory dependencies. The optional environment passed
`uv pip check --offline` for 97 packages. The trial wheel contained all 24 byte-identical
migrations and the Ossie and CAS definitions. The separate grant and experimental SQL
are operator files outside the wheel. The scheduled runtime uses its own pinned psycopg
environment. Analysis needs its explicit extra in a separate environment.

After authorisation, recheck remote heads, protection and checks. Fast-forward #12 to the
repair, retain original ancestry and merge each reviewed increment with a merge commit.
Verify the merged tree, retarget the next draft to main, review the effective diff and rerun
checks. Stop on divergence. The integrated branch is one follow-up after #15.
Earlier increments have incomplete backup coverage. No intermediate deployment.

The committed reference passed 565 offline tests with all optional dependencies enabled.
PostgreSQL 17.11 with pgvector 0.8.7 ran 303 tests, with 301 passing and two opt-in
cached-model checks skipped. Both synthetic and production-sized rehearsals returned
empty problem lists. The documentation update adds no code changes.

## Migration and access

[0024](../../../src/jobwatch/postgres/migrations/0024_condition_claims_v06.sql) adds two
columns, three checks, one index and four views, with no new tables. Existing claims
with applicant modalities survive. A legacy sponsorship claim fails the entire transaction
with SQLSTATE 23514 because its availability cannot be inferred. The regression test
checks rollback, preservation and an idempotent retry. Existing migrations 0001–0023
are byte-identical to #15. Identity history remains a proposal, tested separately as 0025.

The migration enables collector inserts. The [grant script](../../../sql/postgresql/proposals/condition_research_access.sql)
checks the exact 0024 filename and digest and allows SELECT on four condition views for
the two existing read roles. The synthetic rehearsal applied it twice, checked the exact
eight effective changes, excluded payload access and tested the [agent queries](../../../sql/postgresql/proposals/condition_queries.sql)
through the read tool. Both schema responses were below 95,000 bytes of 131,072.
Education views and queries are separate owner experiments. The grant script requires
a separate decision before production use. Processing remains opt-in, starting with
listed priority/review adverts and preserving historical versions.

## Recovery

Use the [operator runbook](workstreams/integration-identity/PRODUCTION_UPGRADE_RUNBOOK.md)
and [rehearsal](workstreams/integration-identity/rehearse_upgrade.py) with a fresh private
short path. The synthetic rehearsal took 471 original rows through 15→24, including
interruption tests, mixed releases, exact independent restore and return to v15. The
failed v24 database was preserved. The application and agent runtime must be upgraded
together inside one drained window. The old overview exceeds its limit and the old
backup tool refuses the new ledger.

The [M6c recovery archive](qualification-m6c-pg17.md) supplies the authorised
production-sized public rehearsal. Its checksum matched. It contains 11,070 retained
versions, registrations and captures. The isolated `--from-23` path restored the
manifest, applied 0024 and checked all original rows, permissions, sequences and
definitions. Only the expected condition schema and collector grant changed.
The second backup restored exactly on a fresh network-isolated server, with a second
restore refused. The upgraded archive contained 179,734 rows across 68 tables. The final v23 input restore took
42.5 seconds. The v24 backup and independent recovery took 78.4 seconds, with 131.9 seconds
for the complete run on the local machine.
The public rehearsal has no real owner records. The separate December production
archive has a valid v15 manifest, but the prior [M5 scope](../m5/qualification-pg17.md)
covered only public tables. Rehearsing the whole archive needs explicit owner authority.
Current production readiness still depends on a fresh authorised backup, a separately
approved window and the host checks. Local timings do not establish host performance.

## Education diagnosis and next review

On the same 262 listed screened versions, 130 produced review cases and one produced
a claim. The [diagnostic](workstreams/semantic/integrated_study.py) confirmed all 589
spans. Of 165 unresolved statements, 142 lack a local modality cue, 108 contain “or”,
four mention a grade and eight have complexity only in surrounding text. The reasons
overlap. At listing level, 123 have conditional or alternative wording, 119 have an
ambiguous binding and 95 have unverified headings. Removing the surrounding-text check
would leave the main problems. These are rule diagnostics, not labelled recall.

Keep QualificationClaim, pathway, subject, enrolment, comparator and exception fields.
Review the 40 blinded education cases before binding list items to headings or modelling
alternative paths. Preserve the original wording and keep abstention for unresolved scope.
Use the same private review page for the ER pairs and condition cases. No scores or
predictions appear there. Save partial answers locally and resume from the exported JSON.

Keep the current crawler, Teamtailor first and SuccessFactors next. The seven-host
private proposal remains bounded at 56 requests and 40 MB. No external domain becomes
permitted by discovery alone. ER stays in shadow with no additional Jev spend.
