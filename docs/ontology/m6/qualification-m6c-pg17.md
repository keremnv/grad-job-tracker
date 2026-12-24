# M6c and ontology backup — first disposable PG17 CI qualification

24 December 2026. Exact tested commit
[`64fc42d`](https://github.com/keremnv/grad-job-tracker/commit/64fc42d30d4faa666df1fd74d174884282a653d0),
on `qualify/m6c-ci`: M6c feature head `e1bf6ed` plus only the isolated workflow.
This is a **failed** run, not a deployment or production import authorisation.

- [Regular Tests run 51474768713](https://github.com/keremnv/grad-job-tracker/actions/runs/51474768713): passed.
- [Disposable qualification run 51474768691](https://github.com/keremnv/grad-job-tracker/actions/runs/51474768691),
  [job 159072573034](https://github.com/keremnv/grad-job-tracker/actions/runs/51474768691/job/159072573034):
  Python 3.12; dependency installation and offline suite passed; Docker
  PostgreSQL 17.11/pgvector 0.8.7 harness failed. No production database,
  real-model invocation, or live crawl is involved in this test workflow.

| Suite | Count | Result |
| --- | ---: | --- |
| Offline with optional dependencies | 460 | All passed |
| PostgreSQL | 265 | 260 passed, 1 failure, 2 errors, 2 opt-in real-model skips |
| Expanded synthetic backup/restore tests | Included above | Passed (not equivalent to recovery readiness) |
| Standalone complete SQL rehearsal | Not executed by this workflow | Open |

## Exact failures from the CI job

| Test | Observed failure | Required correction |
| --- | --- | --- |
| `test_focused_discovery.FocusedDiscoveryTests.test_actual_receipts_evidence_and_candidate_only_boundary` | ForeignKeyViolation on `evidence_locators_source_locator_fkey`: source_locator was JSON text `{"column":0,"line":1}`, not an existing locator ID. | Preserve actual HTML source selector and a valid locator reference or correctly omit optional parent; do not disable FK. Validate capture-to-document-to-link-to-registration lineage in regression. |
| `test_ontology_foundation.OntologyFoundationTests.test_v15_upgrade_and_physical_contract` | AttributeError: test patches `jobwatch.postgres.importer.load_migrations` after the backup inventory refactor removed that attribute. | Reconcile prefix validation/test patch with the new shared inventory, preserving migration checksum and schema expectations. |
| `test_importer.ImporterTests.test_unexpected_schema_objects_are_not_silently_adopted` | Expected "Unexpected tables", observed "Unexpected or missing tables in jobwatch schema; refusing verification". | Preserve fail-closed unexpected/missing-table checks and test the correct diagnostic. Do not relax validation. |

The actual `test_snapshot_dump_exact_restore_private_owner_data_and_nonempty_refusal`,
`test_calendar_selection_rows_restore_exactly_with_their_audit` and
`test_two_fresh_imports_and_actual_backup_restore_with_owner_records` passed in
this run. These fixture results are encouraging but not a full qualification
of production recovery, including runtime/memory, independent recovery,
real owner-row preservation and historical manifest compatibility.

Next: correct the three failures, rerun the workflow and full separate SQL
rehearsal, record exact corrected commit/result, then complete
[backup recovery gates](BACKUP_RECOVERY.md) and [M6c gates](M6C.md).
Retain the full phased [continuation roadmap](../IMPLEMENTATION_STATUS.md).
