# M1 — Physical schema crosswalk and additive migration

21 December 2026 · Implementation branch based on main efe7c01 · [logical v0.2 contract](../v0.2/README.md) · [machine-readable crosswalk](physical_crosswalk.json) · [migration 0016](../../../src/jobwatch/postgres/migrations/0016_ontology_foundation.sql)

## Decision

Reuse the authoritative PostgreSQL database, schema and identifiers. Migrate incrementally. This milestone lays down an **inert physical foundation**, not a second database, dual writer, publication service or replacement collector. The current migration ledger and 0001–0015 are unchanged. No migration has been applied to production.

Ossie → LinkML → PostgreSQL remains the generation strategy. The generated DDL is the basis of new entity fields, enums and associations. The integration uses explicitly reviewed SQL to map existing physical identities and retain safeguards: 0016 projects the generated structures into ordinary snake_case names, reuses four legacy tables without altering their shapes, and applies the v0.2 correction register to new relations. Future ontology changes produce a new reviewed migration and rerun the crosswalk/catalogue test, not modifications to an applied migration or a general custom Ossie compiler.

## Physical crosswalk

The JSON crosswalk maps all 30 entities, 20 enums, scalar fields and 12 multivalued associations. SQL uses native bigint and UUID FKs where logical string identifiers denote existing entities.

| Concept | Authoritative physical relation | Treatment |
| --- | --- | --- |
| Employer | employers.id, name | Reuse bigint ID; no copy of notes or private fields. |
| Source | sources.id, provider, employer_id | Reuse; scope_key = provider + ':' + lower(board), consistent with existing namespace. Region and other endpoint settings remain in the plan scope definition and provider contract. Optional entry resource is a new source_entry_resources row. |
| RecruitmentListing | postings.posting_key, source_id, native_id | Reuse; provider key is source-scoped, not a cross-source opportunity ID. |
| ListingVersion | posting_versions.id, posting_key, title, posting_url | Reuse UUID; advertised URL maps to posting_url. Optional specific application URL in listing_version_application_urls. Leave unknown routes unknown. listing_version_documents links to real document versions. |
| RecruitmentProgramme / RecruitmentOpportunity | recruitment_programmes / recruitment_opportunities | New identities. Existing leads remain intact; derive links/claims only from supported observations, no automatic consolidation. |
| Observation | listing_observations | New history including repeated unchanged sightings. Existing posting_events still describe changes; do not transform missing historical per-run membership into negative observations. |
| AcquisitionPlan / Decision / Run | acquisition_plans, acquisition_decisions, acquisition_runs | New plan revisions and decisions. An enumerated run uses the existing collection_runs UUID as acquisition_run_id text and a typed, same-source collection_run_id FK. Generic exploration/monitoring can have no old receipt. |
| FetchAttempt / Payload / CapturedRepresentation | fetch_attempts, payloads, captured_representations | New receipt and content-addressed byte storage. Original parsed records remain in posting_versions.evidence; no fabricated raw HTTP captures. |
| CoverageAssessment | coverage_assessments, coverage_evidence_captures, coverage_evidence_attempts | New scoped receipt and evidence relationships. Existing collection_runs absence_safe, status and ordering remain authoritative. |
| Resource / LinkOccurrence / DiscoveryOutcome | resources, link_occurrences, discovery_outcomes, discovery_outcome_support | New acquisition/discovery evidence. Existing discovered_boards, discovery_candidates and snapshots remain operational handoffs. No automatic activation from model output. |
| DocumentVersion / EvidenceLocator | document_versions, evidence_locators, document_derivations | New evidence identities. retained_posting_version_id may reference existing immutable parsed record without copying bytes or asserting HTTP capture. New stored representations reference payloads. |
| Transformation / Execution | transformations, transformation_executions and input/reference associations | New provenance. Hamilton declarations remain versioned code; actual execution inputs recorded here. |
| Assertion and eight typed details | assertions, identity_claims, programme_membership_claims, role_claims, qualification_claims, condition_claims, location_claims, timing_claims, compensation_claims | New evidence-backed subjects and supersession relations. Existing verifications, deadlines, source-derived fields and screening remain unchanged for clients. Interpretations may disagree. |

Existing embeddings, FTS, BM25, retrieval views, source validators, registration and source-locked publisher, rescreening, owner applications, calendar, triage and all agent authorization boundaries remain. Integrate old leads and verifications through explicit mappings which preserve their distinct admission/owner semantics; do not just copy them as apparently corroborated claims.

The existing legacy-only import/reconciliation table inventory recognises the new empty relations and fails closed once any ontology records exist; it cannot faithfully reconcile ontology-era data with the frozen Git snapshot. Existing backup/restore rules are unchanged.

### Physical decisions beyond v0.2

- P01: optional extensions use two one-to-one tables rather than adding fields to existing rows (including preserving owner audit JSON and existing queries). Source.scope_key is a deterministic expression, not independently stored truth.
- P02: generic acquisition_runs carries optional collection_run_id with matching UUID string, source and original ordering. The existing run is authoritative for ordered publication; the diagnostic checks agreement. A future publisher must enforce it atomically. Do not backfill independent old-run rows solely to fill the graph.
- P03: same-source and same-version FKs protect new observations. A seen result requires the run, version and observed time; absence requires a scoped receipt tied to the same run and source. The audit requires the underlying successful absence-safe collection receipt. Coverage semantics depend on the provider-specific adapter.
- P04: retained parsed record references avoid duplicating bytes. The digest must match the existing immutable posting version digest; the audit detects mismatch. Never claim the original HTTP body was captured.
- P05: indexes serve run, source, evidence and assertion queries; performance remains unmeasured.
- P06: SELECT for existing local owner and collector roles; no runtime INSERT, UPDATE, DELETE or TRUNCATE on new tables, no new remote agent/embedding role grant. Introduce narrow write privileges with corresponding publication/validation code.

Retain the v0.2 S01–S07 correction rationale. Native FK-compatible keys, physical extensions and these supplemental safeguards are reviewed mappings rather than silently dropped ontology semantics. The full-corpus diagnostic is a fixture oracle, not a production trigger or substitute for provider validation and transactional protection.

## Tests

### Actual local rehearsal

[results-pg16.json](results-pg16.json) records the test on a fresh, temporary PostgreSQL 16.2 single-user cluster. The baseline uses **13 existing migrations, excluding 0004 and 0014**: the embedded pgvector is 0.6.2 rather than the required 0.8.7, and the 0014 generated-column alteration requires PostgreSQL 17. No old SQL was edited, no extension version was spoofed, and the partial ledger is confined to a discarded cluster. Migration SQL executed with SET ROLE to the non-superuser migration role. This is not a full v15-to-v16 qualification.

- 30 entities, all 259 logical relationships, 20 enums, 12 association tables, including 86 single-column FK checks plus both reused stronger composite FKs.
- 40 new physical relations (26 new entity tables, 12 associations, two extension tables). Four core entities reuse existing tables.
- 18 legacy tables' rows and ACLs unchanged; 13 legacy view definitions unchanged. All new tables empty after migration.
- No new runtime write or remote/embedding read privileges.
- Physical fixture links old UUID/bigint/text identities without copying evidence. Tested programme announcement, repeated unchanged sightings, HTTP 304, failed check, valid empty enumeration, revision and six as-of cutoffs. Zero clean diagnostic findings; 12 invalid writes rejected; six injected cross-record defects detected.

### PostgreSQL 17 qualification

The new tests/postgres/test_ontology_foundation.py uses the existing verified disposable Docker test harness, applies the actual prefix through 0015, seeds a populated legacy state, applies 0016 with the real migrator, checks idempotence and legacy ACL/data/view preservation, and runs the core fixtures. The existing schema inventory and per-test truncation include the new relations. See the [qualification report](qualification-pg17.md) and [catalogue results](results-pg17.json) for the PostgreSQL 17.11 and pgvector 0.8.7 runs.

Run on a development machine, not production:

```sh
python -m pip install -e '.[postgres]'
scripts/test_postgres.sh
```

The additional catalogue audit can be reproduced with Python + PyYAML and PostgreSQL binaries containing vector 0.8.7:

```sh
python -m pip install PyYAML
python docs/ontology/m1/validate.py --pg-bin /path/to/postgres/17/bin
```

In a limited PostgreSQL 16.2 environment, explicitly use --partial-pg16. This skips only 0004/0014. The script generates a fresh single-user cluster, executes migrations as the migration role, audits read-only catalogues with the bootstrap role and discards the cluster; no production connection string accepted. Do not consider this flag an acceptable replacement for full tests.

## Next milestone (M2)

Integrate capture into the existing collector rather than starting another worker:

1. Extend current pre-network run registration with the acquisition plan/run and bounded attempt bookkeeping. Bind original bytes, metadata, status, hash, clock and coverage to actual provider requests. Keep existing validation and exact source-scoped identity.
2. Publish per-run membership with a version UUID even for unchanged sightings, atomically alongside the existing run outcome. Store attempted/failed observations faithfully. Use a scoped validation gate and source-first lock. No network or model inference under publication locks.
3. Reuse retained parsed evidence with honest origin labels; retain original bytes for new captures. Start with one existing structured ATS provider and deterministic fixture transport. Test 304, partial/failed enumeration, uncertain COMMIT, stale run, retries, caps, unchanged sightings and replay.
4. Keep old client/owner workflows unchanged. Review runtime grant deltas with the adapter; no production deployment.

### Entity resolution (M4)

Agreed first implementation: deterministic identifiers and lexical candidate union (normalised BM25, title/location trigrams and exact fingerprints as applicable). Preserve [C5](../../archive/c5/README.md) and the [public system comparison](https://github.com/keremnv/grad-job-tracker/blob/exp/c5-system-comparison/docs/c5/compare/README.md) as optional learned-blocker research. Historical candidate generation recovered 151/153 proxy continuities with 693 pairs; the learned route added only one with ~1,050 extra pairs. This is not evidence of cross-source recall.

During/after M3, prepare a separate independently labelled recruitment-pair benchmark, holding out employer groups and later dates, including recurring intakes, same-title negatives, route changes, cross-source and conflicting cases. At M4 compare rules alone versus rules plus Jev on identical candidates, including precision of accepted links, recall/abstention, calibration and cost; keep scores/provenance in shadow mode and never merge uncertain listings. Jev is not needed for routine provider-ID matching or publication policy. The experiment can be handed to a repo-side experiment agent when actual samples and an approved inference budget are available.
