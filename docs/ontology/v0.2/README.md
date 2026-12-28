# Graduate Job Watch · ontology v0.2

21 December 2026 · Consolidated review model · [Ossie source](graduate-job-watch.ossie.yaml) · [Results](results.json) · [Decision register](../../archive/ARCHITECTURE_DECISIONS.md)

This is the working domain and acquisition contract for implementation. It extends [C1 v0.1](../../archive/c1/README.md), which remains unchanged for regression testing. It also consolidates the acquisition decisions in [B2](../../archive/b2/README.md), [B3](../../archive/b3/README.md), [B4](../../archive/b4/README.md), [B5](../../archive/b5/README.md) and [B6](../../archive/b6/README.md). None of the schema or fixture files is a production migration.

## Architecture

```mermaid
flowchart TD
  A[Discovery: Jev-guided frontier] --> B[Acquisition: HTTPX, provider adapters, bounded browser fallback]
  S[PostgreSQL scheduling and run registry] --> B
  B --> P[Payloads, fetch receipts, coverage]
  P --> D[Immutable document versions]
  D --> C[Structural projection and Cassis / UIMA CAS]
  D --> M[Direct structured-field mapping]
  C --> M2[Versioned semantic mapping]
  M --> K[Knowledge integration and entity resolution]
  M2 --> K
  K --> I[PostgreSQL claims, observations, provenance and revisions]
  P --> I
  I --> E[SQL, FTS / BM25, optional vectors, evidence access]
  E --> X[Agent]
  O[Ossie ontology] --> L[LinkML and SQL generation plus reviewed corrections]
  L --> I
  O --> M2
  H[Hamilton: declared computational dependencies] --> M2
  H --> K
```

The arrows identify responsibility and information flow. Ossie specifies shared concepts and relationships. It is not a crawler, runtime knowledge graph or extraction model. UIMA owns transient document-local annotations. Hamilton owns the declared computational graph; individual executions and evidence references describe actual use. Provider validation and existing publication controls retain operational authority. PostgreSQL is the persistent knowledge infrastructure.

## Model at a glance

| Module | Concepts | Capability |
| --- | --- | --- |
| Recruitment identities | Employer, RecruitmentProgramme, RecruitmentOpportunity, Source, RecruitmentListing, ListingVersion | Stable identities and source-specific versions; preserve optional, revisable cross-listing resolution. |
| Observations | Observation | Visibility in a particular window; distinguish seen, scoped absence, insufficient coverage and unchecked. |
| Acquisition and discovery | Resource, AcquisitionPlan, AcquisitionDecision, AcquisitionRun, FetchAttempt, Payload, CapturedRepresentation, CoverageAssessment, LinkOccurrence, DiscoveryOutcome | A plan is not an attempt; an attempted fetch is not a captured document; a discovered resource is not necessarily an authorised source. |
| Evidence and computation | DocumentVersion, EvidenceLocator, Transformation, Execution | Immutable representation, source-field/span selectors, versioned transformation and actual inputs. |
| Claims | Assertion, IdentityClaim, ProgrammeMembershipClaim, RoleClaim, TimingClaim, LocationClaim, QualificationClaim, CompensationClaim, ConditionClaim | Typed interpretations, original wording, scope, basis, support and supersession. |

```mermaid
flowchart LR
  R[Resource] --> F[FetchAttempt]
  P[AcquisitionPlan revision] --> U[AcquisitionRun]
  U --> F
  F --> C[CapturedRepresentation]
  C --> B[Payload SHA-256]
  C --> D[DocumentVersion]
  D --> E[EvidenceLocator]
  U --> V[CoverageAssessment]
  V --> O[Observation]
  L[RecruitmentListing] --> LV[ListingVersion]
  O --> LV
  LV --> D
  A[Assertion] --> E
  A --> LV
  A -. alternative subject .-> I[Employer / Programme / Opportunity]
  A --> T[Typed claim detail]
```

The alternative subject is exclusive with a listing-version subject. An observation references a version only for a sighting. One fetch can have no capture (e.g. transport failure), a partial capture, or a complete one. A 304 references an earlier compatible representation rather than inventing a new body. Discovery decisions, links, outcomes and supersession are omitted from the second diagram for readability.

### Changes from v0.1

- Ten acquisition concepts and eleven enum types added. All 29 previous concepts, their identifiers and relationships are retained except two intentional changes to reference types and the wider assertion subject constraint.
- `Observation.run_ref` and `coverage_ref` become typed references instead of opaque strings. Legacy operational receipts must be mapped to real records before enforcing them. Unknown coverage stays unknown.
- `Assertion.about` keeps its original meaning for listing-version subjects. Three optional typed references allow standalone employer, programme and opportunity assertions. Require exactly one subject. The separate subject-table and separate assertion-family alternatives remain documented in C1. This avoids manufacturing vacancies for programme announcements, while preserving existing joins.
- A month-only or otherwise partially known timing value has `normalised_value` alongside original wording and precision. Do not synthesise calendar days. A programme date does not automatically apply to every advert.
- Document versions link to captured representations, payload hashes and producing executions where known. Evidence locators may retain source links, field/path schemes and source order. Consistent offset units and exact source alignment remain mapping obligations.
- Direct source-faithful listing properties remain on ListingVersion. Independently revisable interpretation remains in typed claims. There is no applicant model or learned crawler feature model in this release.

## Cross-layer mapping and ownership

| Interface | Concrete contract | Implementation authority |
| --- | --- | --- |
| A → B | Resource and observed link occurrence; plan revision, chosen link/eligible frontier reference, decision reason and budget; reserve each actual request including redirects, robots and retries | JevCrawl-derived focused frontier, bounded policies, common HTTPX transport; no learned scheduling |
| B → evidence | Attempt outcome, request variant, transfer-decoded retained bytes, SHA-256 and capture completeness; HTTP headers/validators; rendered DOM separately identified; WARC export optional | Provider/HTTP adapters; bounded Playwright fallback only where necessary |
| B → D | CoverageAssessment references run, source, scope, contract version and supporting attempts/captures; only authorised successful full enumeration may yield absence | Existing provider validators and ordered publication path, not Jev or an LLM |
| B → C | Immutable raw or derived document, ordered sections, JSON paths or HTML provenance, projection recipe and links; retain original representation and structured fields | Existing provider JSON plus HTML projection; C2/Cassis, [B6](../../archive/b6/README.md) |
| C → D | Versioned mapping from cue/target/context annotation features or structured field to Ossie detail and evidence locator; validate types and declared computational inputs | Python contracts and Hamilton, [C3](../../archive/c3/README.md); use C4 generator checks, preserve unresolved mentions/scope-review envelope until mapped |
| D → D | Candidate blocking and decision model experiments feed supportable IdentityClaim results; resolution policy, explicit revisions and actual input execution; never silently merge source IDs | Entity-resolution component and C6 publication authority |
| D → E | Agent-facing current projections plus source evidence, scoped uncertainty and as-of histories; raw fields remain accessible | SQL, existing FTS/BM25, optional vector retrieval; agent may interpret unresolved content |

The first implementation should reuse the current source IDs, collection run identities/order, posting keys, immutable posting versions and posting events. Existing discovery bookkeeping is the bridge to Resource and DiscoveryOutcome. Existing posting projections remain the compatibility boundary for current clients. These are logical mappings, not a one-to-one physical migration prescription. Establish the actual legacy column and identifier crosswalk against the production migrations before writing the new adapter. Maintain existing provider-specific absence rules, including positive-only exploration and Workday checks. No invented backfill of missing attempts, capture bytes or evidence. Keep owner data and owner actions separate.

### Scheduling

Retain B5 deterministic cadence: normally daily for known ATS boards and time-sensitive programme/application pages, twice daily during configured peak periods; weekly for stable careers pages, and weekly/fortnightly configurable Jev rediscovery. Bound discovery and retry budgets. The schedule revision is persisted as configuration, not a new scheduling language. Record actual decisions and attempts for inspection/evaluation. The learning projects discussed earlier (CBR, relational features, model training and partial pooling) are research backlog only.

## Generator and reviewed correction register

Actual tools used: Ossie JSON Schema v0.3.0.dev0, ohi via neverblink-linkml 0.19.3, LinkML 1.12.2 and PostgreSQL 16.2. [Generated LinkML](schema.linkml.yaml) and [raw PostgreSQL DDL](schema.generated.sql) are reproducible, disposable outputs. [Supplements](supplements.sql) are the intentionally small handwritten physical/semantic correction layer. No custom compiler is necessary for the tested subset.

| ID | Correction retained or added | Reason |
| --- | --- | --- |
| S01 | Absolute instants as timestamptz (23 columns) | Raw generator drops offset awareness; wording/zone retained separately. |
| S02 | Eight inverse unique keys | Raw generator does not enforce the detail-side OneToOne relationship. |
| S03–S05 | Identity target, unique replay order, exactly one typed subject, time/span/observation consistency | Preserve C1 safeguards and extend the subject and observation contract. |
| S06 | Payload bytea, bigint size and SHA-256/length validation | Physical immutable-byte representation outside the logical model. |
| S07 | Checked local acquisition shapes, temporal order and explicit references | Detect malformed plan, receipt, capture and coverage records before publication. |
| Publication diagnostics | [findings.sql](findings.sql) | Cross-table invariants including evidence support, exactly one typed detail, revision order/cycles, capture/reference scope and absence entitlement. |

Every supplement has a rationale. Retain a correction until the same regression passes without it. Recheck generated catalogues after upstream or ontology changes. The model's associations have set semantics; ordered occurrences use explicit ordinals. Do not enable arbitrary Ossie expressions or infer runtime constraints from untested syntax.

### What actually passed

| Metric | Raw generated schema | With corrections |
| --- | ---: | ---: |
| Entity types | 30 | 30 |
| Tables (including 12 association tables) | 42 | 42 |
| Enum types / literals | 20 / 95 | 20 / 95 |
| Columns | 271 | 272 |
| Foreign keys | 86 | 88 |
| Offset-aware timestamps | 0 | 23 |
| Unique detail-side links | 0 | 8 |

All 259 declared relationships, range and required/multivalued flags, identifier keys, FKs, enum values and generated relation schemas checked against the catalog. The 29 C1 concepts were compared with the frozen baseline. Ossie shape validation passed and ohi reported no omitted-construct warnings. LinkML emitted 374 MissingRecommendedSlot lint warnings and one NoTreeRootClass warning; this relational schema intentionally lacks a single document root. These warnings are recorded rather than suppressed.

The synthetic fixture covers a programme announcement before a listing; a Jev-style discovery decision and supported verified-source outcome (no actual model call); identical body deduplication; one normal enumeration, one 304 revalidation, one insufficient check and one valid empty enumeration. It preserves the same version on repeat sighting, records an independently revised programme interpretation, checks three historical assertion cutoffs and five visibility cutoffs, and verifies that scoped absence does not erase the last positive sighting. The fixture has no positive closure claim. Fourteen malformed writes were rejected, and all eight deliberately injected cross-record faults were reported by the diagnostic. The clean fixture returned zero findings.

These are synthetic contract tests, not a new C2/C3/C7 end-to-end extraction run or validation of real provider accuracy. They do not establish production concurrency, privileges, immutable write controls, end-to-end provenance completeness, evidence quote alignment, cache validator semantics, or a migration procedure. The audit is a whole-corpus test oracle and must be scoped and protected in the real publication transaction. Provider-specific validators must establish complete membership within the contract; the SQL cannot infer this from an HTTP status or count. Configuration references and unresolved extraction envelopes still need physical persistence and validation. Legacy observations lacking receipts cannot be assumed complete. The frozen C1–C8 experiments remain relevant, especially [C7](../../archive/c7/README.md) for CAS-to-PG integration and replay.

## Reproduce

Use unprivileged Python 3.12 in a fresh checkout with PostgreSQL 16.2 `initdb` and `postgres` available on PATH. Fetch the exact upstream schema Git blob (not a mutable branch version), and verify the expected SHA-256. It is not vendored here.

```sh
cd docs/ontology/v0.2
gh api repos/apache/ossie/git/blobs/36f17b5d9627df40f09c93ddf331b7e489ad5874 --jq .content | base64 --decode > ontology.json
sha256sum ontology.json
# expected: 6533a58e345b918303182dc553c5a3ad3ecf79d9b24408d57487b0f9bde45630
python -m pip install neverblink-linkml==0.19.3 linkml==1.12.2 linkml-runtime==1.12.2 jsonschema==4.26.0 PyYAML==6.0.5
python validate.py
```

The script generates LinkML and DDL, creates a new temporary local single-user database, loads and checks both schema forms, runs the fixture and fault injection, writes results.json and removes the cluster. No remote DB connection or live crawling. Generated statement ordering can vary without changing schema semantics.

## Build sequence from here

1. Map current PostgreSQL data and publication contracts to the v0.2 entities; add a reviewed migration and compatibility adapter in an implementation branch. Exercise real legacy receipts and unknown history without discarding existing data.
2. Integrate one existing structured ATS adapter and one public employer careers page: HTTPX capture, bounded Jev link discovery, source verification, explicit coverage and existing publication ordering. Check real JSON and HTML projections.
3. Connect the Cassis annotations and C3 contracts, Hamilton, evidence locators, persistence/revisions and entity resolution. Reuse the C7 regression and extend it to real captures and the wider assertion subjects. Use entity-resolution experiment results to choose the production candidate generation and matching settings.
4. Expose agent retrieval and as-of queries. Compare SQL/BM25, optional vector and hybrid against representative questions and evidence requirements; test freshness, coverage, extraction, retrieval and replay together.
5. Expand provider/source coverage only with bounded acquisition and existing operational controls. No production deployment until migration, correctness, concurrency and rollback tests pass.

Do not reopen each earlier architecture choice simply to begin implementation. Revise the model where a real example exposes a representation or integration gap. Keep a record of that evidence, the alternatives and the corresponding regression test.
