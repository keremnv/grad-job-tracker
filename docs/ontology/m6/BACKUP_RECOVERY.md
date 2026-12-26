# Ontology-aware backup and recovery — qualification candidate

**24 December CI update:** the [corrected M6c PG17 run](qualification-m6c-pg17.md)
passed both suites (460 offline, 263 PG passes and two model skips). Both the
synthetic populated-ontology/owner-data dump+restore and independent synthetic
vector restore tests passed; legacy fingerprint fixture checks passed too.
Production-sized independent populated-ontology restoration, historical archive
compatibility beyond fixtures, capacity and remaining recovery gates stay open.
This is partial evidence, not recovery clearance.

**Later the same day:** independent recovery of a populated 467 MB ontology database passed on PG17 within 1 GiB
of memory. See the [third qualification](qualification-m6c-pg17.md). Real owner rows, a production-era archive and
the production host itself remain untested.

M6a/M6b proved the registration and routing paths in disposable PostgreSQL.
The existing production backup gate rejects every database containing ontology
records. Removing that gate alone is not sufficient: the legacy row
serialization assumes bytes are ASCII and cannot reliably serialize arbitrary
binary evidence or exact decimal budgets.

## Contract

- Retain the existing PostgreSQL 17 custom archive, exported transaction
  snapshot, independently provisioned pgvector 0.8.7, role prerequisites,
  manifest-last upload and exact sequence-state verification.
- Version the row fingerprint inside the existing format-2 manifest as
  `postgres-jsonb-row-sha256-v2`. PostgreSQL hashes each complete row's JSONB
  representation, with fixed output/session settings, including raw bytea and
  exact numeric values. Sort the row hashes and hash the collection with count
  per table. No raw row content appears in the manifest. Server-side hashing
  avoids fetching/decompressing each binary capture into Python; hashing still
  requires reading every retained row, and the hash list consumes memory
  proportional to the largest table.
- Verify the exact migration ledger and exact reviewed table inventory, including
  *all* ontology, analysis, dependency, resolution and employer-registration
  tables. New tables must extend the inventory deliberately. Refuse unknown
  ledger entries, changed migration checksums, missing or additional tables.
- Continue checking the original schema and security receipts; additionally
  include enum labels and order, sequence definitions and row-level policy
  definitions for the new fingerprint. Old mode/schema receipts remain unchanged.
- Accept historical format-2 archive modes on restore only with an approved
  migration prefix, and evaluate the original hash algorithm. Legacy manifests
  cannot certify populated ontology tables. Do not silently migrate a restored
  database. Format-1 archives still require the pinned legacy bundle.
- The legacy Git import/reconciliation command remains explicitly **legacy
  only**; backups no longer depend on that importer's empty-ontology guard.

## Qualification

Local: 446 offline tests ran: 440 passed, 5 skipped, one inherited UNIX socket
test prevented by the sandbox (not changed). Four additional inventory tests
pass. The single-user PG16 hash rehearsal
(`rehearse_backup_hash.py --pg-bin ...`) passes binary and 20th-decimal-place
sensitivity and time-zone/bytea GUC independence.

Required before production: run the complete `scripts/test_postgres.sh` suite
on PG17.11/pgvector 0.8.7, with the expanded real dump+restore test (register
an employer from a synthetic dataset; retain non-ASCII bytes, exact numeric
budget, owner lead and audit). Confirm old-mode verification on the legacy-only
fixture and independent network-isolated recovery. Measure duration and memory
on an authorised disposable copy of the production-sized data including
representative ontology captures; verify receipts and a fresh restoration.
Do not publish an import, deploy, change the backup timer or promote a target
until these gates pass. Keep the existing backups and recovery bundle.
