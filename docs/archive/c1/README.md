# C1 · Recruitment ontology 0.1

20 December 2026 · Review draft · [Ossie source](recruitment.ossie.yaml) · [Architecture](../ARCHITECTURE_V0_1.md) · [Decisions and L1–L7](../ARCHITECTURE_DECISIONS.md)

**Purpose.** Answer questions about a particular advert with evidence, even before we know which other adverts describe the same opportunity. Preserve what was knowable at a cutoff. Make it possible to correct an interpretation without manufacturing a change by the employer.

## How to read the model

The four identifiers most likely to be confused are the source-scoped listing, the version of its contents, the underlying opportunity and our assertion about that version. All may change independently. A mapping can interpret the same version more than once. A stable opportunity may have several listings. Identity decisions themselves can be corrected.

```mermaid
flowchart TD
  S[Source] --> L[RecruitmentListing]
  L --> V[ListingVersion]
  O[Observation] -->|seen version if present| V
  V --> D[DocumentVersion]
  E[EvidenceLocator] -->|anchors to| D
  A[Assertion] -->|about| V
  A -->|supported by| E
  A -->|produced by| X[Execution]
  X --> T[Transformation]
  Q[QualificationClaim] -->|example detail| A
  I[IdentityClaim] -->|separate assertion| A2[Assertion]
  A2 -->|about| V
  I -->|possible target| R[RecruitmentOpportunity]
```

Diagram shows a subset. The same assertion structure applies to every detail. An assertion has exactly one detail at publication. The heading and item can both support it. A second independent claim gets a second assertion. A new interpretation may supersede an old one or coexist in dispute. A newer timestamp alone decides neither.

| Group | Entity types | Identity rule |
| --- | --- | --- |
| Advert | Source, RecruitmentListing, ListingVersion | Keep existing stable IDs. Native keys are source-scoped and may be reused. A repeated sighting can point to an existing version. |
| Recruitment | Employer, RecruitmentOpportunity, RecruitmentProgramme | Keep these optional until we can substantiate an identity. A programme can outlive its annual intakes. |
| Evidence | Observation, DocumentVersion, EvidenceLocator | Separate checking a source from retaining content and locating a passage in a particular representation. |
| Computation and interpretation | Transformation, Execution, Assertion | Version the operation, identify the run and give each independently revisable conclusion an ID. |
| Claim details | IdentityClaim, ProgrammeMembershipClaim, RoleClaim, TimingClaim, LocationClaim, QualificationClaim, CompensationClaim, ConditionClaim | Use typed values where useful for filters. Preserve context when query-time reasoning is safer. |

These 20 entity types and 9 value types are a logical design. Generated tables for operational concepts are test targets. They do not imply duplicating existing production records.

## How the agreed questions constrain C1

| Question | Records to consult | Required distinction |
| --- | --- | --- |
| L1 · 2027 graduates | RoleClaim and TimingClaim | Graduate labelling, an intake, an employment start and an explicit graduation window are separate claims. A year alone cannot establish eligibility. |
| L2 · Degree and grade | QualificationClaim with heading and item evidence | Required, preferred, accepted, explicitly waived and unresolved differ. Preserve the comparison, classification system, subjects, conditions and alternatives. Group alternative paths only with explicit evidence. |
| L3 · Manchester | LocationClaim and assertion scope | An office mention cannot establish an offered work location. Do not combine options from unrelated departments. |
| L4 · Application timing | TimingClaim and Observation | Distinguish stated opening, valid-through, deadline, no fixed deadline, rolling policy and observed presence. A missing claim establishes none of these. |
| L5 · Reopening | IdentityClaim, observations, explicit closed/open claims and their timing | Reappearance alone supports only renewed visibility. Require consistent identity and evidence of closure then renewed acceptance. |
| L6 · Pay | CompensationClaim | A bonus is not base pay. Keep currency, scope and period with the amount. External estimates are outside this draft. |
| L7 · Work content | ListingVersion → DocumentVersion → retained text | Read and cite original responsibilities. Leave subjective AI depth or suitability to the querying agent. |

### Boundary with C2 and C3

Cassis owns transient annotations such as a grade mention. A mapping supplies C1 with locators for the exact source fields or versioned text spans and enough context to justify modality. A structured field can skip the CAS. Hamilton can determine possible dependencies from declarations. Execution and evidence links preserve actual use. Reference versions are deliberately opaque here. The detailed dependency registry, CAS types and runtime mapping format belong to subsequent work.

For the Palantir example, keep the engineering-background wording and heading. Do not infer a mandatory degree. For Graphcore retain the experience alternative. For Cambridge Consultants emit separate rolling and no-fixed-deadline claims when both are stated. Never infer present availability from those policies.

### Deliberate limits

- This first model scopes assertions to listing versions. An independent employer announcement without any listing can be retained as a document. Programme-only assertions need a broader subject model before integration. Candidate identity decisions remain reversible.
- Preserve raw employer wording alongside optional ESCO and HECoS references. The [vocabulary crosswalk](../ARCHITECTURE_V0_1.md) guides mapping. The model makes no equivalence claim between a source field and an interpretation.
- Conditions and branch scope are currently text plus evidence. If a question requires mechanical comparison across several locations and pathways, introduce typed scope links before using them for exclusion. Avoid treating unknown as false.
- No applicant or owner records, subjective rankings, detailed recruitment campaigns, visual document modelling or full eligibility language. Observation is a logical projection from run receipts. Retain the real coverage, execution and authorisation machinery.

## Choices to revisit with real cases

**Property storage.** Hybrid is the working default after the [eight-question property review](PROPERTY_DECISIONS.md). The [C2 experiment](../c2/README.md) tests the first structural inputs. Store source-faithful title, advertised URL and application URL directly on ListingVersion. Their identity and history follow the immutable version. Retain field locators or a deterministic route to the source. If parsing changes, preserve the original version and version the corrected projection. A source field is not a verification of current availability.

- Direct properties can also be typed rows, such as a list of qualification requirements owned by a version. This saves joins. Independent correction, disputed scope, differing evidence or historical interpretation then need explicit field-level history or versioned snapshots.
- Typed assertions carry separate identity, evidence, recording order and revisions. Prefer them when a conclusion can change independently of the source. Return simple current projections to readers in either model.
- Universal assertions remain an alternative if even source fields repeatedly need their own revision or dispute history. Compare storage, reads and correction complexity against hybrid on the same examples.

**Subject scope.** Keep Assertion.about → ListingVersion for the experiment. Do not manufacture a listing for an employer announcement. Preserve the document and defer the unattached interpretation. Revisit when a real programme announcement or cross-listing rule cannot be represented or answers a recurring question incorrectly.

| Candidate | Advantage | Cost or test |
| --- | --- | --- |
| Typed subject links to listing version, opportunity, programme or employer | Concrete foreign keys and explicit alternatives | Enforce exactly one primary subject. Adding a new kind changes the schema. |
| Shared subject identity with typed subtypes | One reference and uniform history queries | Enforce subtype integrity and distinguish subject identity from document evidence. |
| Separate assertion families by subject | Different validity and evidence rules per family | Check for duplicated revision logic and harder cross-subject queries. |

Use a programme announcement before any vacancy, a later advert with a location exception, and an unchanged advert reinterpreted after a parser fix as comparison cases. Preserve both the earlier answer and the corrected answer. Do not silently apply a programme rule to every listing.

## Generation experiment

Validated against Apache's [Ossie JSON Schema](https://github.com/apache/ossie/blob/main/ontology/ontology.json), Git blob 36f17b5d9627df40f09c93ddf331b7e489ad5874. The spec version is 0.3.0.dev0. Validation checks document shape. ohi reported no omitted constructs in this fixture. Its separate schema report returned 176 MissingRecommendedSlot warnings and one NoTreeRootClass warning. The model is relational and has no single document root. The absence of import warnings does not establish fidelity.

Generated 28 PostgreSQL tables, including association tables, and nine enums. Ran the checks before and after the overlay in a disposable PostgreSQL 16.2 single-user database. Input is a synthetic employer statement with one heading and grade, reviewed twice. The two assertions simulate a correction to a reading of unchanged evidence. No live employer state or deployed pipeline was tested.

| Check | Generated DDL | With experimental overlay |
| --- | --- | --- |
| As of record 1, then record 2 | required → preferred | required → preferred |
| 10:00+01 and 09:00Z denote the same instant | False | True |
| Detail rows after trying to attach two qualification details to one assertion | 2 | 1 |

The timestamp columns originally dropped the offset. A OneToOne assertion link produced a foreign key without the required uniqueness. Retain generation with a reviewed SQL supplement for now. The overlay enforces uniqueness *within* each detail table. Cross-table exclusivity, at least one locator, valid scope, acyclic revisions, immutable history, supported absence, consistency between observation and version, and reference integrity for operational receipts still require publication checks or additional constraints. Test these before any real migration. A generated schema is never applied directly to production.

## Reproduce

Use a fresh directory and an empty disposable database only. Put the Ossie file beside ontology.json from the revision above. Use Python 3.12, neverblink-linkml 0.19.3, linkml and linkml-runtime 1.12.2, SQLAlchemy 2.1.10, PyYAML and jsonschema. Save the following as validate.py.

```python
import yaml,json,jsonschema,ohi_linkml
from pathlib import Path
s=Path('recruitment.ossie.yaml').read_text()
d=yaml.safe_load(s)
jsonschema.Draft202012Validator(json.load(open('ontology.json'))).validate(d)
print('validated',len(d['concepts']))
with ohi_linkml.load_ossie(s,schema_id='https://example.org/gjw/c1') as m:
    Path('schema.yaml').write_text(m.serialize())
    print(m.not_imported)
    print(m.report)
```

Run `python validate.py`, then `gen-sqltables --dialect postgresql schema.yaml > core.sql`. Load core.sql once in the disposable database. Run the checks below, apply [supplements.sql](supplements.sql) on the still-empty tables, then repeat the checks. The test rolls back its fixture. The overlay modifies the generated schema and assumes no existing data.

### Checks

```sql
-- Disposable empty database after loading the generated DDL only.
BEGIN;
SET LOCAL TIME ZONE 'UTC';
INSERT INTO "Source" VALUES ('s','fixture','board');
INSERT INTO "RecruitmentListing" VALUES ('l','s','native1');
INSERT INTO "ListingVersion" VALUES ('v','l','Graduate Engineer');
INSERT INTO "DocumentVersion" VALUES ('d','synthetic-digest','synthetic text');
INSERT INTO "ListingVersion_documents" VALUES ('v','d');
INSERT INTO "EvidenceLocator" VALUES ('h','d','heading','What we value'),('i','d','item','2:1');
INSERT INTO "Transformation" VALUES ('t1','interpret','1'),('t2','interpret','2');
INSERT INTO "Execution" VALUES ('x1','t1','2026-10-01 10:00+01'),('x2','t2','2026-10-02 10:00+01');
INSERT INTO "Execution_input_documents" VALUES ('x1','d'),('x2','d');
INSERT INTO "Assertion" (assertion_id,about,basis,produced_by,recorded_at,record_order,revision_reason) VALUES
 ('a','v','system_interpretation','x1','2026-10-01 10:00+01',1,NULL),
 ('b','v','system_interpretation','x2','2026-10-02 10:00+01',2,'Interpret the heading as a preference');
INSERT INTO "Assertion_support" VALUES ('a','h'),('a','i'),('b','h'),('b','i');
INSERT INTO "Assertion_supersedes" VALUES ('b','a');
INSERT INTO "QualificationClaim" VALUES ('q1','a','required','2:1'),('q2','b','preferred','2:1');
SELECT cut, string_agg(q.modality::text, ',') AS result
FROM (VALUES (1),(2)) c(cut)
JOIN "Assertion" a ON a.record_order<=cut
JOIN "QualificationClaim" q ON q.assertion=a.assertion_id
WHERE NOT EXISTS (
  SELECT FROM "Assertion_supersedes" link
  JOIN "Assertion" newer ON newer.assertion_id=link."Assertion_assertion_id"
  WHERE link.supersedes_assertion_id=a.assertion_id AND newer.record_order<=cut
)
GROUP BY cut ORDER BY cut;
-- Compare equivalent instants. An instant-preserving column would return true.
SELECT recorded_at = '2026-10-01 09:00+00'::timestamptz AS preserves_instant FROM "Assertion" WHERE assertion_id='a';
-- This should be rejected under the ontology's one-to-one rule.
DO $$ BEGIN
  BEGIN
    INSERT INTO "QualificationClaim" VALUES ('duplicate','b','required','2:1');
    RAISE NOTICE 'duplicate accepted';
  EXCEPTION WHEN unique_violation THEN RAISE NOTICE 'duplicate rejected';
  END;
END $$;
SELECT count(*) AS details_for_b FROM "QualificationClaim" WHERE assertion='b';
ROLLBACK;
```

### PostgreSQL correction register · C1 v0.1

Maintain [supplements.sql](supplements.sql) as the custom layer. Keep generated DDL disposable. The SQL targets empty experiment tables only. Existing production rows require a separately reviewed migration and known timestamp semantics.

| ID | Origin | Change and regression case |
| --- | --- | --- |
| C1-S01 | Observed generation loss | Preserve absolute instants with timestamptz. Compare equivalent UTC and offset timestamps. Original wording and zone remain separate evidence. |
| C1-S02 | Observed generation loss | Restore OneToOne uniqueness per detail table. A second qualification detail for one assertion must fail. Exclusivity across different tables remains open. |
| C1-S03 | Domain safeguard | Exactly one identity target. Test a claim with no target. |
| C1-S04 | Replay safeguard | Unique bigint record order. Test a duplicated order. Allocation under concurrency remains open. |
| C1-S05 | Observation safeguard | A sighting requires a version and scoped absence requires a coverage reference. Test both missing references. A reference alone cannot establish complete coverage. |

For every ontology or generator change, regenerate from scratch and check the original DDL and supplemented DDL separately. Record the versions, affected invariant, counterexample and result. Retire a correction only when the unchanged test passes without it. Preserve its ID and rationale in history. A separate semantic gap from the [D5 probe](../D5_GENERATION_PROBE.md) is the loss of derived_by. Require an explicit implementation or reject that construct before publication.

**Additional regression checks.** Insert the following before ROLLBACK in the supplemented run only. All four bad writes were rejected in a fresh PostgreSQL 16.2 run. These fixtures exercise selected cases, not every table.

```sql
DO $$
BEGIN
  BEGIN
    INSERT INTO "IdentityClaim" VALUES ('bad','a','candidate');
    RAISE EXCEPTION 'S03 accepted no identity target';
  EXCEPTION WHEN check_violation THEN NULL;
  END;
  BEGIN
    UPDATE "Assertion" SET record_order=1 WHERE assertion_id='b';
    RAISE EXCEPTION 'S04 accepted duplicate recording order';
  EXCEPTION WHEN unique_violation THEN NULL;
  END;
  BEGIN
    INSERT INTO "Observation" (observation_id,listing,window_ref,outcome,recorded_at) VALUES ('bad','l','w','seen',now());
    RAISE EXCEPTION 'S05 accepted a sighting without a version';
  EXCEPTION WHEN check_violation THEN NULL;
  END;
  BEGIN
    INSERT INTO "Observation" (observation_id,listing,window_ref,outcome,recorded_at) VALUES ('bad','l','w','absent_in_scope',now());
    RAISE EXCEPTION 'S05 accepted absence without coverage';
  EXCEPTION WHEN check_violation THEN NULL;
  END;
END $$;
SELECT 'guards passed' AS status;
```
