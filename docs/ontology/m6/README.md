# M6a — employer registration (implementation candidate)

Base: qualified M5 `a47b95117b002f2176a2e88b0c74635d7d5e1998`.
No production writes, live HTTP requests, paid calls, scheduling or activation.
Source research: [published catalogue](https://github.com/keremnv/grad-job-tracker/tree/research/employer-population-sources/docs/employer_sources).
The subsequent feasibility report was supplied by the owner as aggregate research;
its commit and the reported `feat/m2-identity-verification` branch were not visible
when M6a was implemented. Do not merge that branch wholesale or reuse its 0016
migration. Migration 0021 follows the exact qualified M5 prefix.

## Decisions

- Static catalogue, refreshable local snapshots: Stapply UK postings, gender pay
  gap and GOV.UK organisations; existing ATS inventories supplement them.
  Visa sponsors are lookup-only. Dataset and posting evidence ranks discovery,
  not eligibility, suitability, current openness or verified board ownership.
- All routes (dataset, directory, posting, manual, agent) use one candidate
  contract and registration writer. Discovery and activation remain separate.
  A submission is **not** an HTTP capture, canonical employer or verified source.
- The two logical changes in Ossie v0.5 are a namespaced
  `EmployerIdentifierClaim` and optional employer relation on `DiscoveryOutcome`
  with `employer_website` discovery kind. No new ontology entity for each dataset.
  A GOV.UK content ID refers to an organisation page/record, and a Companies
  House number to a legal entity; neither unconditionally identifies a recruiting
  employer. Source-reported identifiers are candidate claims, never unique
  employer keys. Existing assertion/evidence/execution relations are reused.
- The two inbox/review tables are **physical operational staging**, not additional
  canonical domain entities. The review history is append-only; the latest review
  by review_id determines the current association. No automatic name/domain merge.
  An operator may explicitly associate an existing employer or create a reviewed
  new employer without attaching an unverified careers URL. The classical
  blocker exposes name, host, known board and namespaced ID reasons separately.
  In M6b verified first-party evidence should be usable for bounded automated
  resolution via the existing identity verification policy; the present reviewed
  path is deliberately inert and is not a plan to review 21,000 names manually.
- Existing payload/document/locator/transform/execution tables preserve the
  allowlisted public input projection, row ordinal, source URI, original supplied
  file SHA-256 and observation/record times. The projected JSON is exact as
  retained, **not** the byte-for-byte upstream CSV, Parquet or JSON file. The
  file digest describes the file supplied, including a prepared local CSV export
  if used. Retain original snapshots and manifests off Git according to source
  terms. No invented fetch attempt, original URL observation, CAS or raw archive.
- The collector can append registration evidence and candidate identifier claims;
  only the existing owner/operator role can write review outcomes or create
  canonical employers. No new grants to online agent roles, no change to owner
  action authority. The agent route is a submission contract, not a deployed
  writable MCP tool. Public inputs are untrusted; URLs are syntactic hints only.
- Explicit observed timestamps, with idempotent exact snapshot replay and real
  recording time. Corrections append reviews rather than mutate old evidence.
  Claims from earlier associations remain evidence; join the latest review for
  current associations. No semantic extraction or Hamilton DAG changes needed
  for straightforward source-field projection.

## Physical crosswalk

| Concept | Relation | Note |
| --- | --- | --- |
| Resource | resources | Source URI, not necessarily a fetched resource |
| DocumentVersion, Payload | document_versions, payloads | Content-addressed allowlisted projection |
| EvidenceLocator | evidence_locators | JSON pointer and exact retained field; source row in registration |
| Transformation, Execution | transformations, transformation_executions | Versioned projection/claim publication |
| Employer | employers | Existing canonical registry |
| Registration inbox (operational) | employer_registrations | Candidate, source metadata and hints |
| Identity review (operational) | employer_registration_reviews | Explicit revision history |
| EmployerIdentifierClaim | assertions, employer_identifier_claims, assertion_support | Candidate external ID after accepted association |
| DiscoveryOutcome | discovery_outcomes | Employer link and kind; no fabricated discovery runs |

## Local import

No routine implicitly opens a database or fetches a dataset. The repository-side
agent must use the disposable development restore and explicit collector/owner
connections. Use `dataset_candidates` for local CSV (Stapply postings, ATS
inventory, pay gap), or a local organisation JSON list / API `results` snapshot.
Stapply Parquet-to-CSV preparation is off-host; do not download the whole global
dataset here. Include the columns `company,country_iso,title` and, when available,
`ats_type,company_website,url,location,is_stale`. Pay-gap uses `EmployerName`,
`CurrentName`, `CompanyNumber`, etc.; preserve leading zeros. Inventory fields
are `name,ats,slug,url`. GOV.UK uses `title,content_id,web_url,format,details`.
If content_id is absent, do not invent one from the slug.

Use the original observation time (timezone aware) and actual source URI.
For a bounded batch, using a supplied explicit **development** collector connection:

```python
from jobwatch.discovery.employer_seeds import dataset_candidates
from jobwatch.postgres.employer_registration import import_batch

batch = dataset_candidates(path, "stapply_postings", source_uri=dataset_uri,
                           observed_at=snapshot_observed_at, limit=500)
receipt = import_batch(dev_collector, batch, actor="operator:dataset-import")
# Persist the receipt/cursor off Git, resume with start_after set to the record
# ordinal of the final candidate and expected_sha256 to its snapshot_sha256.
```

No snapshot timestamp should be fabricated from the file date. Each accepted
candidate is atomic; exact replay is idempotent. Source files are hashed before
and after parsing; changing files or mismatching resume digests are rejected.
File and per-call limits apply. Skip non-GB or explicitly stale postings; the
title heuristic is an operational signal and does not reproduce the research
agent's manually adjudicated list of about 780 employers. No implicit agency
removal, entity deduplication, or board verification is claimed.

For an explicitly cited manual/agent/posting submission use `submission` then
`register_candidate`; this retains relevant fields of the supplied record,
not the actual cited website. Do not submit private/secret data or restricted
third-party content. Use `registrations_needing_review` (bounded),
`candidate_matches`, and `review_registration` with an expected latest review ID
under the owner/operator role, or `create_reviewed_employer` for approved creation.
`publish_identifier_claim` on the collector connection is optional after review
and idempotent. For current associations, query:

```sql
SELECT a.about_employer, i.namespace, i.value, i.status, i.assertion
FROM jobwatch.employer_identifier_claims i
JOIN jobwatch.assertions a ON a.assertion_id=i.assertion
JOIN jobwatch.employer_registration_reviews r ON r.review_id=i.registration_review
WHERE r.review_id = (
  SELECT max(x.review_id)
  FROM jobwatch.employer_registration_reviews x
  WHERE x.registration=r.registration
);
```

Do not treat the result as a verified identifier.

## Qualification status and next work

- 111/111 tests passed in the available M5 subset + M6a (6 new offline tests).
  This workspace is a partial checkout, not the full 429-test M5 suite.
- Disposable single-user PG16.2, 19 migrations and six SQL rejection checks
  passed (`rehearse_sql.py --pg-bin ... --partial-pg16`). Skips 0004
  (pgvector 0.8.7 requirement) and 0014 (PG17 generated-column syntax).
  Checked actual schema, registration/claim writes, permissions, subject
  constraints, unchanged source/activation counts. The environment rejects
  local server sockets and has no Docker; the four Python PG integration tests
  must still run against the repository's labelled PG17/pgvector test container.
- Qualify on PG17.11 + pgvector 0.8.7, full offline + `scripts/test_postgres.sh`,
  then reconcile input/receipt counts and idempotency on an approved development
  snapshot with a small permitted real source sample. No production deployment,
  paid inference, network crawling or actual employer imports have been run.

M6b: reconcile overlapping unpushed/legacy identity branch; fix the discovery
queue's Workday representation and pagination completeness, handle exact board
joins, verification and staged activation; qualify SmartRecruiters, Oracle and
SuccessFactors individually. Do not relax the activation cap merely because
input candidates expanded. M6c: Jev-guided focused crawling from known employer
resources, bounded scheduling and acquisition coverage evaluation. No learned
crawler or web-scale employer discovery.
