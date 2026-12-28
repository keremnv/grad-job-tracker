# Graduate Job Watch · Architecture v0.1

20 December 2026 · Consolidated design for review · Phase 1

[Decision history](ARCHITECTURE_DECISIONS.md) · [Operating principles](../ARCHITECTURE_PRINCIPLES.md) · [Domain model](#domain-model) · [First integrated demonstration](#first-integrated-demonstration)

Graduate Job Watch helps a graduate find opportunities early, check the evidence behind a result and understand what changed. A querying agent can read beyond the structured fields. The owner retains control of personal decisions.

**How to read this document.** The A–G decisions and D7 guarantees carry forward. The concrete types, mappings, interface examples and experiment below are proposed defaults. They are not deployed features. The decision register retains the reasons for earlier choices. Change a default when a counterexample, a measurement or a new product requirement justifies doing so.

## What success looks like

Start with a recurring question a user might actually ask.

> Which Manchester software roles could I start after graduating in June 2027? Which are new since my last check, and did any really reopen?

Return a short list with employer, role, location basis, start or cohort evidence, application timing, last check and application link. Separate supported matches from plausible matches needing a check. Explain changes against a named cutoff. A user should be able to see the exact wording behind a disputed claim in one follow-up. State which boards were covered and which checks failed. Never imply the search covers the whole market.

| Motivation | Design consequence | Evidence of success |
| --- | --- | --- |
| More useful search | Discover sources beyond known boards. Keep uncertain candidates visible. | Verified incremental relevant listings per request budget, time to discovery and missed cases. |
| Better everyday experience | Explain why each result appeared, distinguish freshness from availability and group probable duplicates reversibly. | Time and tool calls to answer a fixed set of questions, citation accuracy and unsupported exclusions. |
| Engineering experience | Test ontology constraints, UIMA and dependency tracking on the same real task. | Reproducible comparison and an explanation of which complexity paid for itself. A negative outcome is useful. |
| CV and portfolio | Make one complete system demonstrable, including failure handling. | Public-safe fixtures, a working demo, an architecture decision, a measured result against a baseline and a reproducible command. Claim only results actually measured. |

## Architecture at a glance

```mermaid
flowchart TD
    A["A · Focused discovery"] --> B["B · Acquire and record coverage"]
    B --> V["Immutable source versions and observations"]
    V --> P["Structured field adapters"]
    V --> C["C · UIMA document analysis"]
    P --> M["D · Validated mappings"]
    C --> M
    O["Ossie domain definitions"] --> M
    M --> K["PostgreSQL assertions and identity links"]
    K --> E["E · Retrieval and agent tools"]
    V --> E
    V --> G["G · Replay and evaluation"]
    K --> G
```

F covers storage, execution and operations across the diagram. PostgreSQL remains authoritative. Keep the existing Python application, identifiers and working retrieval paths during migration. A substantial internal change is acceptable. A rewrite needs its own cost and benefit case.

### A–G responsibilities

| Area | First pass | Important boundary |
| --- | --- | --- |
| A · Discovery | Start from employer seeds, follow relevant careers links within a request budget, identify boards, corroborate identity, deduplicate and schedule revisits. Record why a candidate was selected or skipped. | Deterministic and non-agentic. Discovery finds candidates. A source must satisfy the existing verification and activation policy before routine collection. |
| B · Acquisition | Use provider adapters, employer HTML, embedded JobPosting JSON-LD and XML sitemaps. Preserve parsed provider records, original wording, field paths, ordered sections, links and version-specific locators. | Record scope, failures and whether absence is meaningful. Exclude PDF, Office, OCR and visual layout work initially. |
| C · Extraction | Use UIMA CAS with DKPro as the leading document experiment. Preserve headings and list membership. Add recruitment types where needed. Compare deterministic extraction with model-based alternatives only on demonstrated gaps. | Preserve the original representation and trace decoding. Structured fields can bypass UIMA. Unmodelled advert text remains available to agents. |
| D · Integration | Define domain concepts in Ossie, validate mappings, persist assertions and resolve identity conservatively. Maintain explicit revisions and historical views. | Extraction produces evidence-backed interpretations. A recognised phrase alone is insufficient to assert a rule. |
| E · Retrieval | Keep SQL, symbol-aware and stemmed full-text search and BM25. Evaluate optional vector and hybrid ranking on the same questions. Return reasons and evidence with results. | Search works without model inference. Absence from a ranking cannot establish closure or ineligibility. |
| F · Operations | Use existing AWS and PostgreSQL operations. Test the Java/Python boundary in a local batch first. Keep private owner data separate from public evidence and evaluation exports. | No new service, production migration or new permission follows from this design. Rehearse backfill, rollback and identifier preservation. |
| G · Evaluation | Freeze inputs and expected answers. Use INCEpTION for inspection and reference preparation if useful. Export versioned evaluation sets with Arrow/Parquet. | Evaluate system outputs. Human reviewer performance is outside scope. Record input versions, code, configurations and costs. |

## Domain model

[C1 review draft and PostgreSQL checks](c1/README.md) · [Ossie definitions](c1/recruitment.ossie.yaml). Start here for the executable model and remaining publication constraints.

### D3 and D4 · What has its own identity?

Give something an identity when it changes independently, is referenced from multiple places, has its own evidence or history, or supports an important recurring question. Check that it can be identified reliably and that a field or relationship would lose useful information. A domain type need not become a table, a persisted object or a filter.

| Concept | Identity and minimum information | Boundary |
| --- | --- | --- |
| Employer | Stable internal ID, names, aliases and evidenced source links | Keep recruitment brand and legal employer distinguishable when the evidence warrants it. |
| Source | Provider, endpoint or board, verified scope and relation to employer | A board can serve several employers. |
| RecruitmentListing | Source-scoped advert identity with stable internal ID and native key where available | Mirrors the existing posting identity. URLs and titles can change. A reused native key with conflicting evidence needs review. |
| ListingVersion | Immutable version of an advert tied to its source representation | Repeated sightings can reuse a version. A change in interpretation is recorded separately. |
| RecruitmentOpportunity | Optional ID for a particular recruitment intake or role with evidence of shared identity | Multiple listings can describe one opportunity. One advert can cover several opportunities. Headcount can be a value. |
| RecruitmentProgramme | Optional enduring named programme spanning intakes | Keep the programme distinct from its annual intake. A future programme announcement need not imply an application is open. |
| DocumentVersion | Immutable captured or derived representation with its source, format and processing version | A listing may draw on several documents and a page may cover several roles. |
| Observation and collection run | Run identity, source, scope, observed time, recorded time, coverage and version memberships | Distinguish successful sightings from failed or unchecked periods. |
| Annotation and evidence locator | Document version, view, span or field path, exact source wording and relevant structural context | Offsets belong to a specific representation. Keep heading and item locators together where needed. |
| Assertion and revision | Subject, property or relationship, typed value, scope, evidence, producing execution, effective time if known and recording history | Keep competing interpretations and supersession reasons. Record uncertainty explicitly. |
| Transformation and execution | Stable definition ID, declared dependencies and version. Execution records actual inputs, outputs and versions used. | Potential impact and actual provenance answer different questions. |

```mermaid
erDiagram
    SOURCE ||--o{ RECRUITMENT_LISTING : publishes
    RECRUITMENT_LISTING ||--|{ LISTING_VERSION : has
    RECRUITMENT_LISTING }o--o{ RECRUITMENT_OPPORTUNITY : describes
    RECRUITMENT_PROGRAMME o|--o{ RECRUITMENT_OPPORTUNITY : groups
    COLLECTION_RUN }o--o{ LISTING_VERSION : observes
    LISTING_VERSION }o--o{ DOCUMENT_VERSION : draws_on
    DOCUMENT_VERSION ||--o{ EVIDENCE_LOCATOR : anchors
    EVIDENCE_LOCATOR }|--o{ ASSERTION : supports
```

The diagram shows conceptual relationships. Persist the evidence, status and history of uncertain identity links. Never force a match to ingest a listing. Start with at most one named programme per opportunity as a testable simplification. Retain separate records when identity is uncertain. Use explicit identifiers and corroborated links first. Similar text, location and dates can generate candidates for review.

### Recruitment vocabulary and coverage

Use [Schema.org JobPosting](https://schema.org/JobPosting) as a source vocabulary. The table maps meanings, with deliberate local extensions. Preserve the original values and record any lossy normalisation. Reuse [ESCO](https://esco.ec.europa.eu/en/use-esco) identifiers for occupations and skills and [HECoS](https://www.hesa.ac.uk/innovation/hecos) for UK academic subjects when the match is defensible. Record taxonomy versions. A subject code cannot decide whether an employer accepts a related field. Defer HR Open Standards exchange profiles until a source or consumer requires them.

| Capability | Standard properties to start from | Graduate Job Watch interpretation |
| --- | --- | --- |
| Identity and classification | identifier, title, hiringOrganization, occupationalCategory, employmentType, totalJobOpenings | Preserve source ID and exact title. Separate advertised graduate status, internship, ordinary entry-level, programme and expression of interest. Roles can have multiple classifications. |
| Cohort and timing | jobStartDate, datePosted, validThrough | Separate graduation window, recruitment cycle, employment start, advertised validity, application timing and observation history. Preserve partial dates and precision. |
| Location | jobLocation, jobLocationType, applicantLocationRequirements | Distinguish selectable office, possible placement, remote residence constraint and incidental office mention. Attach each condition to its scope. |
| Education | educationRequirements, qualifications, experienceInPlaceOfEducation | Capture degree level, grade, subject, enrolment, predicted results, alternatives and modality selectively. Preserve conditional wording when flattening would mislead. |
| Experience and skills | experienceRequirements, skills | Prefer explicit thresholds and distinguish desired from required. Leave detailed skill comparisons to agents. |
| Restrictions | eligibilityToWorkRequirement | Preserve stated sponsorship, citizenship and clearance wording separately. Silence is unknown. Distinguish already holding clearance from willingness to obtain it. |
| Compensation | baseSalary, salaryCurrency, incentiveCompensation | Preserve amount or range, currency, period, location and component. Separate advertised compensation from external estimates. |
| Programme and work | employmentType, workHours, responsibilities, jobBenefits | Capture explicit duration and contract type when useful. Keep rotations, project descriptions, benefits and responsibilities readable and searchable. |
| Application process | directApply and source-specific links | Retain application URL, instructions, document requirements, stages and evidence of current availability separately. |

For the first experiment materialise only the fields needed to demonstrate identity, role, location, cohort, qualification and application timing. Other rows define the intended scope. Model a requirement initially as a claim with a modality, a qualification value and optional conditions or alternatives. Keep evidence for the whole clause. Delay a general eligibility rule language and independent entities for headcount positions, campaigns, interview stages and rotations.

Employer intelligence stays modest. Personal facts such as degree, grade and availability can support private filters. The querying agent interprets personal projects and subjective fit during the session. Market analysis remains on demand. Preserve explicit owner decisions through the existing authorised workflows only.

### D5 · Formal mappings before unification

Use separate UIMA and [Ossie](https://github.com/apache/ossie/blob/main/ontology/ontology.md) models. The first describes what a document contains. The second defines recruitment concepts and evidence relationships. Share stable identifiers for equivalent concepts. Ossie's logical dataset mappings are a potential target for structured projections. The CAS-to-domain interpretation still needs a tested adapter.

Require versioned contracts for persistent semantic outputs. Declare input types, field names, reference data, allowed outputs, evidence requirements and the behaviour when context is missing. The executable implementation can be ordinary code. Fail validation for unresolved references, incompatible ranges or silent loss. Keep the choice of direct generation versus LinkML open. Generate repeated definitions only when equivalent semantics are demonstrated. Consider a unified ontology if the two models consistently evolve together.

**Example contract for L2.** Map a grade mention, its governing heading, list membership, qualifying clauses and classification vocabulary to a scoped qualification assertion. Cite both heading and item when they jointly determine modality. A requirement for an engineering background does not imply a degree. If scope is unresolved, return the mention and uncertainty. Keep the subject recogniser usable independently of the interpretation.

| Evidence change | Expected result |
| --- | --- |
| Move the same grade from a required section to a preferred section | Recognition stays stable. Modality changes. |
| Remove the governing heading with no other modality evidence | Keep the grade mention and mark the interpretation unresolved. |
| Add an equivalent-experience clause | Preserve the alternative. Avoid excluding a candidate solely on degree. |
| Explicitly state rolling recruitment | Record an explicit policy with no fixed date where stated. Keep a missing deadline distinct. |
| Update the qualification taxonomy | Identify affected transformations and downstream filters. An independent deadline parser stays unaffected. |

Use the [retained Palantir example and L1–L7 questions](ARCHITECTURE_DECISIONS.md) as fixtures. Compare a direct extractor with a UIMA path on identical source versions. Preserve list headings in both to isolate the contribution of annotations. Run a separate heading-removal test to measure source information loss. Consider rules, Ruta, decision models such as Jev or LLMs where observed errors warrant them. Avoid changing the model and representation simultaneously.

### Execution boundaries and schema generation

| Owner | Responsibility | Handoff |
| --- | --- | --- |
| Ossie | Define domain concepts, allowed relationships and intended semantics. | Stable semantic identifiers and versioned definitions for validation and structural generation. |
| UIMA and DKPro | Own a document's CAS, views, annotations and internal analysis order. | Emit a versioned, immutable result with source locators. Keep mutable CAS state inside this stage. |
| Mapping code | Interpret structured fields or annotation results as scoped assertions. | Versioned contracts reference inputs, targets, context, uncertainty and evidence. These are the only paths that assert recruitment meaning. |
| Apache Hamilton | Connect coarse Python transformations and report potential impact. | Treat a UIMA run as one node. Use versioned inputs including taxonomy and extractor versions. Keep explicit stage contracts for dependencies hidden from Hamilton. |
| PostgreSQL and the publication code | Persist evidence, execution lineage, assertions, identity decisions and revisions atomically. | Expose read projections to agents. Never rely on a processing cache for history. |

**Build time.** Prefer Ossie → ohi → LinkML → PostgreSQL DDL for the supported subset. Review generated changes as migrations. Preserve the original ontology and keep a list of required invariants with their enforcement point. Reject unaccounted losses. Derivations, temporal rules and existing key compatibility need separate checks. See the [D5 experiment](D5_GENERATION_PROBE.md). Defer a custom compiler unless a demonstrated gap cannot be handled cleanly with validation, targeted SQL or an adapter.

**Runtime.** For a heading change, UIMA emits the changed context. The interpretation step revises modality with evidence. PostgreSQL keeps both results. For a mapping-only change, reuse compatible stored annotations when sufficient. A changed recogniser requires fresh analysis. Level 2 reports candidates for review and makes no promise of automatic invalidation.

### D7 · History, dependency tracking and agent experience

Keep the [D7 decisions](ARCHITECTURE_DECISIONS.md) authoritative for historical semantics. Align lineage with [W3C PROV-DM](https://www.w3.org/TR/prov-dm/) and locators with [Web Annotation](https://www.w3.org/TR/annotation-model/). No RDF runtime is required.

- Record each scheduled window and coverage. Distinguish seen, absent in a complete in-scope absence-safe enumeration, inadequate coverage, and known unchecked. Missing historical receipts leave a gap. A positive sighting during a partial run still counts.
- Separate source-effective time when known, observation time, interpretation time and recording order. A newly recorded correction may describe an earlier period. Never insert it into an earlier knowledge snapshot.
- Support three queries independently. What did we know then? What do we now believe about then? What does today's extractor produce on the evidence available then?
- Level 2 is agreed. Validate declared transformation dependencies and derive potential impact. Log actual execution lineage independently. Hamilton is selected for the first implementation. Keep one owner of execution order per stage. A UIMA pipeline can appear as a single transformation until finer detail helps.
- Level 3 is reserved for generated planning, automatic lineage capture and selective recomputation. Compare against full recomputation before trusting it. Include newly recognisable cases.
- Start with run membership and reused immutable content. Compare complete CAS snapshots with reconstructible projections for storage, replay cost and compatibility. Retain historical outputs and their evidence even if a model cannot reproduce them.

**D9 proposed read experience.** Support search by explicit facts and text, inspection of a disputed result, change history since a cutoff, and source coverage. These are behaviours, not four mandatory endpoints. Return evidence IDs, timestamps and unresolved conditions. Keep unstructured text accessible. Make a likely duplicate expandable to all contributing listings.

For example, if a posting disappears from a complete feed on 6 November and returns on 18 November, answer “Seen again on 18 November. I could not verify that applications closed and reopened.” If checks failed between sightings, report the coverage gap instead. Stronger language requires evidence of both events for the same opportunity.

## First integrated demonstration

A deliberately narrow scenario exercises the full architecture, including discovery. Proposed default inputs are a permitted employer careers page and a Lever board with titled sections. Use a linked pair where verified. Otherwise use separate fixtures and make no identity claim.

1. Discover a board from an employer seed, record the link trail and verification result, deduplicate it and schedule a revisit. Compare a fixed and an adaptive revisit policy under the same request budget.
2. Capture one page and one structured advert. Record scope, failure and timestamps. Retain title, locations, section headings, items and direct application links with their source locators.
3. Define the small Ossie model and check the field references in both mapping paths. Use DKPro structures and recruitment-specific annotations. Test a Java UIMA and Python/Cassis round trip before choosing the runtime. Include escaped markup, repeated text and a non-BMP character to detect offset errors.
4. Publish to isolated PostgreSQL with existing IDs preserved. Query through the agent interface for a Manchester graduate role, inspect an uncertain requirement and ask what changed. Demonstrate the answer when no listing matches.
5. Replay a controlled history with changed wording, an unchanged sighting, failed checks, later correction and reappearance. Verify no future information leaks into earlier answers. Compare 30 sightings with two sightings and 28 failed checks.
6. Run the same questions against the existing baseline and the proposed paths. Use frozen inputs and record named failure cases. Keep new production scheduling and migrations outside the experiment.

### How we decide what earns a place

| Comparison | Primary measure | Check for regressions |
| --- | --- | --- |
| Existing source set vs focused discovery | Additional verified relevant listings per 100 requests and discovery delay | Duplicate candidates, false board matches and failed checks. Measure recall only against a known reference set. |
| Direct extraction vs UIMA | Correct modality, alternative handling and source citation on the same examples | Runtime, bytes per version, integration effort and behaviour after a taxonomy change. |
| Current retrieval vs optional hybrid | Recall at k and ranking quality on labelled questions | Latency, unsupported exclusions and lexical-only operation. |
| Historical replay vs expected timeline | Correct evidence and conclusions at each cutoff | No unsupported closure, no future leakage and no loss of contradictory evidence. |
| Agent experience before and after | Correct answers, time and tool calls for the same tasks | Inspect whether fewer calls hide uncertainty or lead to unsupported claims. |

Small fixtures establish correctness and expose trade-offs. Broader performance or CV claims need a representative held-out set, explicit baseline, denominators and reproducible results. Keep a useful architectural experiment even if the simpler implementation wins deployment.

## Core integration checkpoint

[C8 extraction evaluation and coverage audit](c8/README.md) supports preserving date precision and explicit recruitment policies. Next compare deterministic discovery queues and investigate incomplete collection. Validate whole documents before enabling automatic publication.

[C7 integrated replay](c7/README.md) verified scoped updates against full replay at nine cutoffs. Keep PostgreSQL and Hamilton for the next slice. Test heading scope before promoting extracted deadlines automatically.

[C6 knowledge maintenance](c6/README.md) starts with PostgreSQL for durable history and publication, Apache Hamilton for Python dependencies and scoped recomputation in application code.

[C4 compilation audit](c4/README.md) compares three PostgreSQL schema variants, exercises C3 writes and identifies publication checks for C6.

[C3 mapping contracts and executable checks](c3/README.md) connect C2 bindings to provisional C1 qualification and timing claims.

Treat steps 2 and 3 as one design exercise from immutable evidence through retrieval. Work Python-first with Cassis. The [CAS and revision experiment](CORE_CAS_PROBE.md) established basic Python representation and Java batch interchange. It leaves extraction quality, native DKPro components and deployment costs open. Add Java stages where comparison justifies them.

Keep the current search path cheap. Record assertion, execution, input version, evidence locator and supersession links at publication. Use these links for corrections, historical reads and audit. Follow detailed lineage on demand. A definition graph answers what may be affected, while actual evidence links identify recorded uses. Neither by itself establishes what a changed rule would newly recognise.

## Roadmap from this baseline

1. **Consolidation — this document.** Use the domain proposals above as working defaults. D3 scope and D4 identity rules are sufficient to start the experiment.
2. **Information extraction and knowledge integration.** Use retained fixtures. Finalise document boundaries, qualification and deadline contracts, evidence locators and uncertain identity handling. Compare the direct and UIMA paths.
3. **Ontology compilation and integration.** Verify ohi and LinkML against real constraints, the CAS round trip and Level 2 dependency checks. Confirm safe publication and historical replay before expanding inputs.
4. **Discovery and acquisition.** Choose seeds, crawl boundaries, request budget, scheduling baseline and coverage fixtures. Implement the source contracts established above, including the heading regression.
5. **Implementation.** Deliver the complete demonstration in isolation. Integrate incrementally with reversible migrations and preserve the existing public and private boundaries.
6. **Evaluation and revision.** Run the comparisons, document results and promote, revise or drop experiments. Revisit the abstract design only where evidence exposes a limitation.

Keep the larger tool shortlist in the register. No graph database, distributed stream processor, custom general-purpose compiler, alternative search service or new metadata platform is a prerequisite.
