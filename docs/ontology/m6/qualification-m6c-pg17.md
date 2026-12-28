# M6c and ontology backup — first disposable PG17 CI qualification

24 December 2026. Exact tested commit
[`64fc42d`](https://github.com/keremnv/grad-job-tracker/commit/64fc42d30d4faa666df1fd74d174884282a653d0),
on `qualify/m6c-ci`: M6c feature head `e1bf6ed` plus only the isolated workflow.
This first run **failed**; the corrected run below passed both suites. Neither is a deployment or production import authorisation.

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
Retain the full phased [continuation roadmap](../../archive/ONTOLOGY_IMPLEMENTATION_STATUS.md).

## Second qualification — corrected run, 24 December 2026

Corrected code [`320de41`](https://github.com/keremnv/grad-job-tracker/commit/320de418c4d213ecb86daf11b73d64ca8f30dba7)
on `qualify/m6c-ci`. The documentation reconciliation commit precedes the
correction. Both [regular CI 51556944316](https://github.com/keremnv/grad-job-tracker/actions/runs/51556944316)
and [disposable qualification 51556944337](https://github.com/keremnv/grad-job-tracker/actions/runs/51556944337)
completed successfully. [Qualification job 159342370520](https://github.com/keremnv/grad-job-tracker/actions/runs/51556944337/job/159342370520)
logs confirm PostgreSQL 17.11, Python 3.12.16, psycopg 3.3.11, image
`sha256:308bb38b436e7419e929f6cb55a875283b91fa450fe00168280a87b35e184d7f`
(the pinned vector 0.8.7 harness).

| Suite | First run | Corrected run |
| --- | --- | --- |
| Offline with optional dependencies | 460/460 | 460/460 |
| PostgreSQL | 260 passed, 1 failed, 2 errors, 2 skipped | 263 passed, 2 skipped |
| Standalone 23-migration/15-rejection rehearsal | Not run in workflow | Not run in workflow |

All three originally failing tests now pass:
- Direct HTML anchor and JSON-LD locators use exact end-exclusive Unicode
  codepoint spans in strict UTF-8-sig decoded source and store ordinal or
  script selector; no `source_locator` FK is fabricated. The retained binary
  capture remains authoritative. The integration fixture adds BOM, multiline
  and non-ASCII controls and checks quote slices, plus both formal document
  derivation and actual transformation input. No schema or grant change.
- The staged v15→v16 foundation test patches the new shared inventory's
  migration loader (not the retired importer-level alias); its original
  physical invariants and nonempty-ontology refusal still execute.
- The importer test now matches the shared fail-closed unexpected/missing-table
  diagnostic. No weakened guard.

Individual backup tests also passed again, including the independent
network-isolated synthetic **vector** restore, the populated-ontology synthetic
calendar/owner-record restore, and legacy fingerprint fixture checks.
These are different fixture scopes; independent network-isolated **populated
ontology** recovery and authorised representative production-sized recovery
must still be demonstrated. No actual private production records were loaded.

**Conclusion:** M6c integration and ontology-aware backup candidate are
regression-suite qualified in disposable PG17. Keep production on hold.
The separate full SQL and fingerprint rehearsals, live endpoint/transport
qualification, real-size recovery, authority and deployment checks remain
open. Refer to the [continuation roadmap](../../archive/ONTOLOGY_IMPLEMENTATION_STATUS.md).

## Third qualification: local PG17 rehearsals and real saved pages, 24 December 2026

Branch `qualify/m6c-pg17`, from `5b35d92`. PostgreSQL 17.11, pgvector 0.8.7, Python 3.13.12. This section covers offline work only; no production change or activation.

**The database side passes. The crawler had three defects, now fixed; the first broke robots.txt rules. The live pilot has since run: [results](pilot-m6c-results.md).**

| Check | `5b35d92` | After fixes |
| --- | --- | --- |
| Offline suite | 460 of 460 | 468 of 468 |
| PostgreSQL suite, same script and image split over four containers | 263 passed, 2 opt-in skips | 263 passed, 2 opt-in skips |
| `rehearse_sql.py`, 23 migrations, 15 rejection checks | pass | not repeated: no SQL changed |
| `rehearse_backup_hash.py` on PostgreSQL 17 | pass | not repeated: no backup code changed |

### Defects fixed

Each has a test that fails on `5b35d92`.

1. **Forbidden pages could be fetched.** Python's robots parser drops rules after a blank line, keeps only the first `*` group and misses a group that
   names this crawler with a version. It allowed a forbidden page in 6 of 12 probe files. [`robots.py`](../../../src/jobwatch/discovery/robots.py) now
   implements RFC 9309 groups, wildcards, longest match and escapes. It agrees with an independent regular-expression version on 4,000 random rule sets.
   Files with wildcards no longer rule out a whole site.
2. **Navigation could crowd out the job board link.** 3,959 of 5,302 saved employer pages have more than 72 usable links, and two pages lost their
   ATS link that way. ATS links now have their own limit of 72.
3. **Links with spaces around the address were dropped:** 677 on the saved pages.

### Crawler on saved pages

- **Reading:** all 5,302 pages from 35 employers were processed without a crash, and every stored quote matched its page exactly.
- **Full path:** 41 employers replayed through the real crawler, database writer and limits, with keyword scores in place of Jev: 778 requests, 294
  scoring calls. Of 13 evidence checks, 12 found no violations. Request spacing cannot be judged on a simulated clock.
- **Yield:** 5 of 41 employers led to an ATS board. This is not a recall figure: robots rules were not saved, 120 requested pages were missing, and many
  of these employers run their own job sites.

### Transport

- **TLS:** over a real local TLS connection, the pinned connection sent and checked the original hostname. A certificate for another name and an untrusted
  issuer were both refused.
- **Addresses:** six ways of writing a private address, including IPv6 forms that embed IPv4, were refused.
- **Real DNS and employer sites** worked in the [pilot](pilot-m6c-results.md).

### Independent recovery at realistic size

`rehearse_recovery.py` ran the unmodified backup code on a disposable copy holding the public production tables, 13,274 registrations and 778 crawl captures
(467 MB, 68 tables, 179,733 rows), then restored it into a **separate container without networking**.

| Step | Time | Peak memory, 1 GiB container |
| --- | ---: | ---: |
| Fingerprint | 5 s | included below |
| Whole backup step, 118 MB archive | 26 s | 265 MB |
| Restore and verify | 37 s | 166 MB |

Rows, schema, permissions and sequences matched. A second restore was refused, and a change of 0.000001 to one budget was detected. Changing a stored
page was refused by the database itself. The computer is much faster than the production host, and private owner rows were left empty.

### Remaining defects and open checks

1. **A careers link that redirects to an ATS board is not recorded as a candidate.** The redirect is stored, but a candidate needs a link on a page. None occurred in the pilot.
2. **Boards named only in scripts or frames are missed.** In the pilot this lost 3 of 11 known boards.
3. **Most pages exceed 72 links,** so Jev never sees the later ones and nearly every run is marked partial. The pilot did not isolate its effect.
4. **A `Crawl-delay` above the plan's delay rules out the host,** as does a redirected robots.txt.
5. **The older board checker does not read robots.txt.** The pilot wraps it; production use of it is unchanged.
6. **Recovery:** real owner rows, a real production-era archive and the production host's own speed and memory remain untested.
7. **No minimum score:** 46% of the links followed in the pilot scored below 0.1. See the [pilot's list](pilot-m6c-results.md#before-a-larger-pilot).
