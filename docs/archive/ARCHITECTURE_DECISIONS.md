# Graduate Job Watch architecture decisions

19–27 December 2026 · Closed register

**Closed on 28 December 2026.** Record new decisions in [DECISIONS.md](../DECISIONS.md), which also lists the ideas that testing overturned. This register keeps the full reasoning.

For the design itself, start with [the consolidated ontology and architecture v0.2](../ontology/v0.2/README.md) for the current review model, cross-layer mappings, generation audit and implementation sequence. [Architecture v0.1](ARCHITECTURE_V0_1.md) remains the historical first integrated design. This register preserves the decisions behind both.

For the current implementation chain, qualification receipts, blockers and ordered work, start with [the implementation status and continuation roadmap](ONTOLOGY_IMPLEMENTATION_STATUS.md). The older architecture sections provide design rationale, not current release status.

This records design intent alongside [the operating principles](../ARCHITECTURE_PRINCIPLES.md). It does not change production policy or authorise deployment; individual implementation records distinguish candidate, qualified and deployed states. D7 is agreed in direction except where marked open. The other entries preserve the working positions and questions we need to revisit.

## Ontology v0.2 · 21 December 2026

The [consolidated model](../ontology/v0.2/README.md) extends C1 with ten acquisition entities, typed run and coverage references, and explicit alternative assertion subjects (listing version, employer, programme or opportunity). It retains the C1 baseline for regression and preserves the formal mapping boundary between Ossie and UIMA. Generated LinkML and PostgreSQL schemas passed a clean-database catalogue audit. The reviewed SQL corrections and publication diagnostics are recorded with reproducible synthetic fixtures. Production migration, provider validation, real evidence-to-claim integration and concurrent publication are not yet qualified. The earlier learning research below is retained as backlog; the selected first implementation is deterministic acquisition plus Jev-guided exploration, with peak twice-daily monitoring and no learned scheduler. See v0.2 for build sequence.

## Implementation · M1 · 21 December 2026

The [physical crosswalk and migration foundation](../ontology/m1/README.md) is implemented on `feat/ontology-integration`. Reuse existing employer, source, listing and version identities. The additive migration is inert until the publication adapter is qualified. The local partial PostgreSQL 16.2 rehearsal passed; full PG17/pgvector migration chain and integration suite remain required. M2 adds capture and complete observation history; M3 adds validated mappings; M4 compares deterministic lexical candidate generation and rules with Jev on labelled recruitment pairs in shadow mode. Leave learned blocking optional. No production changes.

## A–G register

Working directions as of 21 December. Later results changed A, B and C: keyword rules replaced Jev as the default crawler ranking, the Playwright fallback is not planned for discovery ([M6d](#m6d--discovery-yield--25-december-2026)), and Jev spending is on hold ([M6g](#m6g--integrated-evidence-and-review--26-december-2026)).

| Area | Working direction | Outstanding question |
| --- | --- | --- |
| A · Source discovery | Adopt the JevCrawl-derived deterministic focused crawler. No independent learned crawler in the first implementation. | Qualify source discovery coverage with bounded crawl fixtures and real monitoring. |
| B · Acquisition | Common HTTPX transport over existing adapters; bounded Playwright fallback. Proposed content-addressed PostgreSQL payloads and WARC interchange. Preserve provider-specific absence contracts. Keep deterministic scheduling and the existing Cassis/Hamilton boundary. | Ontology v0.2 consolidated and tested synthetically; B-to-C adapter implementation, interval calibration and rendering qualification. |
| C · Extraction | Extract facts needed across the corpus. Leave contextual interpretation to agents at query time. | Compare rules, conventional models and decision models such as Jev on concrete B and D tasks. |
| D · Knowledge integration | Experiment with explicit ontology constraints over the existing PostgreSQL system. | See D1–D9 below. |
| E · Retrieval | Retain SQL, FTS and BM25. Keep vectors optional and complete hybrid retrieval and evaluation. | Which queries improve enough to justify extra cost? |
| F · Infrastructure | Retain current operations. Evaluate additional AWS services and Apache technologies against measured needs. | Which bottleneck warrants a change? |
| G · Evaluation | Define baselines, representative agent questions and regression cases alongside each capability. | Build a reference set with expected answers and supporting evidence. |

## A/B/D · Acquisition experience and learning · 21 December 2026

**Accepted direction.** Define a separate acquisition module in Ossie with validated references to shared evidence and recruitment identities. Keep the module in the same PostgreSQL infrastructure. Implementation, physical schemas and scoring technologies remain open. See the [guided discovery protocol](discovery/JEV_GUIDED_EXPLORATION.md).

| Record | Boundary and references |
| --- | --- |
| Link occurrence | Anchor and location within a DocumentVersion, with an EvidenceLocator. Preserve separate occurrences of the same URL. |
| Acquisition decision | Reference the eligible candidates, chosen occurrence, policy revision, decision time, remaining budget and selection probability where known. |
| Fetch attempt | Record success, coverage, cost, failures and any returned DocumentVersion. Allow several attempts per decision and no listing at all. |
| Discovery outcome | A versioned interpretation supported by the observed path and relevant assertions. Reference resolved opportunities where available. Keep direct relevance, downstream usefulness and new yield separate. |

These are logical roles. Reuse existing records where they satisfy the contract. C1 Observation is scoped to listing coverage and C1 Assertion to a listing version. Do not invent a listing to describe a failed fetch or an intermediate page. Link Source and Employer only when supported. Treat platform, site template and industry as potentially overlapping classifications.

**Proposed use.** A owns the frontier, exploration and budgets. B records attempts. C and D interpret evidence and resolve identities. Derive task-specific cases and feature rows with SQL and Hamilton. E can supply retrieval primitives. G compares policies on the same frozen inputs. A correction may revise a derived reward while preserving the original action and what the crawler knew then. For a decision at time t, reconstruct features using only evidence and interpretations available by t. Freeze a separate outcome horizon and adjudication cutoff. An unobserved branch stays unknown.

**Alternatives to evaluate.** Start with the existing pilot. Compare similar-case retrieval (CBRkit against simple neighbours), explicit relational aggregates (SQL) and their combination. Compare Featuretools and getML as optional feature discovery methods. Level 4 in the learning discussion means statistical partial pooling across overlapping groups, e.g. employer and platform effects with Bambi/PyMC. It can use case statistics or conventional features. This numbering is independent of the extraction and reward levels. Hold the collection policy fixed when testing representations. Keep Jev scores out of the independent learner.

**Research backlog.** Level 5 relational deep learning (RelBench task design, RelGNN or RelGT). Revisit after enough independent employer groups, observed paths and time-separated outcomes exist to compare against retrieval and tabular models on unseen employers and templates. No new graph store or feature store is required for the pilot.

### Acquisition episodes, revisits and reusable cases · 21 December 2026

**Accepted direction.** Model acquisition specifically. Keep the case reconstruction interface reusable. Preserve the original evidence, actions and policy revisions. Reconstruct decision, route, episode and longitudinal cases with versioned SQL and Hamilton projections. Materialise selected projections for reproducible experiments and costly retrieval. Do not create a second authoritative case store or a universal Experience entity.

- Identify episodes by their investigation objective, target scope, starting points, budget, time bounds and termination reason. Give policy revisions stable references. Keep decision identities and link occurrences tied to the exact source version and locator. Multiple occurrences can refer to the same destination.
- Record a scheduling decision when it selects, defers or budgets a source or employer investigation. A decision can precede an episode and lead to none. Keep the candidate set or a reproducible reference, selection time, policy revision, recorded rationale, resource limits and scheduled time where applicable. Link any resulting episodes to the originating decision. Preserve the difference between planned budget and measured resource use. This is a specialisation of AcquisitionDecision. The mapping to existing scheduler records remains open.
- Derive historical yield, change frequency, uncertainty and suggested revisit time from the evidence available at the cutoff. Retain a prediction with its version and supporting inputs if it informed a decision. An unchosen prediction is not an employer property. Keep chronological ordering, discovery routes and observed navigation graphs distinct. Preserve enough edges to reconstruct alternate paths. Version corrections and invalidate affected projections without rewriting decisions.
- Define each task by the question, evidence available at decision time, admissible comparison population, outcome horizon, identity rule, budget and evaluation metric. Learn similarities or combine signals within that contract. For link selection compare observed path prefixes only. For scheduling compare episodes and employer histories, with explicit coverage gaps. A failed fetch cannot establish a negative discovery label.

**Research proposal.** Compare a fixed structured similarity baseline with separate estimates from text, path and platform neighbours combined by a regularised predictor. Compare against the same predictor without retrieval. Hold the acquisition policy and eligible history fixed. Evaluate link traversal on unseen employers and revisit decisions on later windows with an independent observation reference. Exclude future outcomes and self-matches when constructing training features. Explore learned embeddings and graph matching only if the simpler comparisons justify them. No new package is selected by this decision.

### Discovery research priority after pilot A · 21 December 2026 (historical; superseded below)

**Priority.** Keep Jev-guided exploration and the independent learner trained on verified outcomes as the central experiment. Jev scores may steer collection. Exclude them and selection metadata from learner inputs. Evaluate the learner with Jev disconnected. Keep the production scheduler and source approval rules unchanged.

**Evidence.** [Pilot A report](https://github.com/keremnv/grad-job-tracker/blob/experiments/d1-real-pilot/experiments/guided_discovery/pilot_results/REPORT.md) and [paired estimates](https://github.com/keremnv/grad-job-tracker/blob/experiments/d1-real-pilot/experiments/guided_discovery/pilot_results/pilot_a/analysis.json). At ten requests per employer Jev reached 11 openings and the keyword baseline 10. Ten were on one employer's page. Only two employers exposed positives. Median link-target capture was 32%. No employer had fully trained direct models across every seed of both mixed policies at ten requests. No conclusion about superior learning or reliable lift over rules follows.

**Next proposal.** First audit existing traces with the policy hidden. Label official recruitment destinations, verified ATS handoffs and early-career hubs independently of live opening counts. Count a directly evidenced, empty recruitment portal as a source hit with zero new vacancies. Distinguish observed links to blocked portals from successful visits. Compare the share of employers reached, requests to first hit, unsupported matches, missing captures and unique openings separately. A hub label grounded in a witnessed downstream path remains a separate target. Audit the union of chosen routes for missing snapshots and rerun on a common frozen graph. Never treat an uncaptured destination as irrelevant. Keep the original vacancy comparison intact.

For collection, benchmark Jev against rules with a shared frontier and comparable request, byte and inference accounting. For transfer, preserve J+R versus E+R and add rules with the same exploration probability. Require an adequately distributed set of verified positives, audited negatives and a comparison of trained models before interpreting successor quality. Label fallback results separately. Keep source discovery and vacancy discovery as distinct outcomes. No new calls or paid comparison are authorised by this entry.

**Deferred.** CBRkit sequence and graph comparison, Hivegent-style automatic configuration, TabR and learned retrieval, automated relational feature generation, multilevel models, structural bandits and relational deep learning. Preserve observed navigation paths and as-of evidence so these can be tested later. Revisit retrieval if repeated, comparable past routes exist and the local learner misses paths that past experience could resolve.

## A · Discovery decision after pilot B · 21 December 2026

> Superseded on 25 December: [M6d](#m6d--discovery-yield--25-december-2026) made keyword rules the default ranking. Jev stays optional.

**Accepted.** Adopt the Jev-guided focused crawler based on JevCrawl, with recruitment-specific refinement, deterministic frontier and limited random exploration. Preserve the action/outcome evidence and a small acquisition ontology module. Defer the independent learner, CBRkit, feature engineering and other learned crawl-policy work. The independent learner was originally intended to learn from publicly verifiable discoveries collected under a Jev-guided navigation policy, never from Jev probability targets. Retain the experiment rather than extend it.

**Rationale.** [Pilot B](https://github.com/keremnv/grad-job-tracker/blob/c68a71b2c37f3864d4eef5f51029e073b20be598/experiments/guided_discovery/pilot_results/REPORT.md) observed 25 openings at 4 of 12 employers. Jev with random exploration beat MiniLM with random exploration in all three replicates at ten requests, but the employer sample was too small to establish statistical significance or improvement over the keyword baseline. Transfer gains depended on one employer. Jev cost $0.062 for 742 calls. Its semantic navigation flexibility and low observed cost justify the practical choice. The pilot exceeded the 400-request cap at three employers by 1, 1 and 2 requests because robots fetches escaped the ledger; the run was corrected and stopped on those employers. Use pre-dispatch accounting for subsequent acquisition work.

## C5 · Blocking and matching · 21 December 2026

**Working decision.** Use the classical candidate union (scoped IDs/URLs, fingerprints, trigrams, full-text retrieval) as the initial implementation. Evaluate BM25, and keep vector candidates optional. Jev is the preferred first semantic matcher to evaluate for genuinely ambiguous pairs. Preserve uncertain identity and evidence for revisions. Defer learned blocking until cross-source opportunity data supports an adequate comparison.

**Rationale.** The [private continuity pilot](https://github.com/keremnv/grad-job-tracker/blob/exp/c5-system-comparison/docs/c5/learn/README.md) recovered 151 of 153 earlier listing keys with 693 candidate pairs. A learned SC-inspired route at k=10 recovered one extra at a cost of about 1,050 additional pairs. This proxy tests continuity within sources rather than verified cross-source identity and the classical union had richer inputs. The [public benchmark](https://github.com/keremnv/grad-job-tracker/blob/exp/c5-system-comparison/docs/c5/compare/README.md) shows genuine supervised encoder gains and complementary candidate unions can help. The benchmark has duplicate-label and split limitations. Retain the experiment work for later.

## B1/B2 · Acquisition source model and transport · 21 December 2026

**Accepted transport direction.** Distinguish enumeration of a defined collection, monitoring an established resource, and exploratory crawling. Reuse the existing provider validation and publication logic. Map the logical roles of Source, Resource, AcquisitionPlan, AcquisitionRun, FetchAttempt, CapturedRepresentation and CoverageAssessment to existing and new records as needed. A single common transport should serve the three acquisition modes; use HTTPX initially and reserve Playwright for bounded JS rendering where required. Prefer documented structured endpoints and static HTML. Measure fallback frequency, resource cost and incremental discovery yield. Preserve JevCrawl's semantic link ranking and deterministic traversal, replacing or adapting the capture layer. Defer Scrapy/Crawlee adoption pending workload need.

**Evidence.** The [B2 proof of concept](b2/README.md) exercised the current ATS adapter and pinned JevCrawl fetcher on a loopback server. HTTPX callbacks preserved Greenhouse adapter output and allowed explicit attempt reservation across redirects, robots, errors and concurrency. urllib can also enforce no-redirect with a custom opener. JevCrawl's HTML fetcher reported a capped oversized body as successful. A shared evidence-aware transport addresses these gaps without replacing the ATS validators. No live crawl, browser execution or comparative framework performance test was performed. B3 will select evidence packaging and payload storage, B4 will consolidate coverage semantics, B5 will settle monitoring schedules and B6 will implement the UIMA input boundary.

## B3 · Evidence capture · 21 December 2026

**Proposed.** Preserve complete bounded source response representation bytes, relevant request and response metadata, observation receipts and capture completeness. Separate immutable SHA-256 payload identity from representation identity, observation time and document processing version. Retain current parsed provider evidence and its publication semantics. Use PostgreSQL bytea payloads initially, with a storage boundary that can support content-addressed S3 placement if measured scale warrants it. Generate standard WARC 1.1 exports from the same authoritative records via warcio. Distinguish repeat 200 payloads from conditional 304 receipts; validate the prior representation, variant and reference in either case. Keep browser DOM and processed CAS as separate representations with explicit provenance. Partial captures and access failures cannot establish completeness or absence. Avoid capturing unnecessary session data, asset archives and screenshots.

**Rationale.** The [B3 probe](b3/README.md) round-tripped WARC 1.1 with two equal 200 responses, a conditional 304 and a changed 200. Four observations referenced two distinct payloads. All eight request/response/revisit records were individually retrieved by compressed offsets; content-coded and decoded bytes and duplicate headers were retained, and intentionally corrupted content was rejected. The probe used the pinned warcio library with synthetic data and an explicit reference resolver. It does not establish production conformance, capture cost or independent browser replay. A relational source of truth retains transaction and historical guarantees; WARC adds portable archival interchange.

## B4 · Enumeration and coverage · 21 December 2026

**Working direction.** Preserve current validated provider enumeration and publication contracts. Record coverage on a scoped acquisition run under a versioned contract. Separate capture validity, enumeration completeness, per-member/field evidence, absence entitlement and publication status. Use the existing provider-specific rules for absence-safe publication, including positive-only Workday sitemap/detail collection. General HTML and guided exploration supply positive evidence only unless a later explicit collection contract is qualified. No new model, coverage confidence score or global employer absence inference. A scoped absence can change visibility but cannot establish closure or reopening.

**Ontology.** [B4 details and acceptance cases](b4/README.md) map the existing C1 Observation (with Visibility enum and current string run/coverage references) to proposed AcquisitionRun and CoverageAssessment roles. Reuse operational receipts; no artificial listings or unnecessary per-run observation rows. The formal C1 file still has 20 entities and nine value types; acquisition roles are currently design-level. Consolidate the Ossie acquisition module, evidence links, source scope and relevant subject extensions after B5/B6 before regenerating schema. Existing C7 synthetic as-of regression covers repeats, failures, scoped absence and reappearance; additional integration cases are recorded for the first slice. No new experiment was required.

## B5 · Scheduling · 21 December 2026

**Working direction.** Keep systemd triggers, PostgreSQL scheduling state and existing deterministic orchestration. Preserve daily monitored ATS enumeration outside peak recruitment periods and collect twice daily during configured peak periods, with the same direction for relevant programme/application pages. Retain the existing bounded directory candidate scheduler. For selected employer resources, use configurable monitoring intervals and occasional bounded Jev-guided discovery/revisits to find new or relocated sources and routes. Ordinary monitoring of known resources does not call Jev. No learned scheduling policy. Separate known-source monitoring from exploration budgets; store plan revisions, due time, actual attempt/coverage receipts and selection/deferral reasons. Do not refresh freshness on failure or deferral. Use deterministic ordering, bounded explicit retry/backoff, existing publication guards and shared pre-dispatch accounting. No independent learned crawler, distributed scheduler or new workflow framework. See [B5](b5/README.md) for the initial cadence proposals and acceptance criteria. No timer or production setting was changed.

## B6 · Acquisition-to-document-analysis boundary · 21 December 2026

**Working direction.** Keep C2/C3's selected DKPro structural types, Python Cassis/XMI, formal mappings and Hamilton dependencies. Pass immutable capture and coverage references, resource/variant metadata, preserved source bytes, declared decoding and projection recipes, and a versioned derived DocumentVersion with verified source locators. Structured fields can map directly with the same provenance; text uses the CAS. Failed or incomplete captures and unresolved interpretations remain visible as appropriate and cannot establish unsupported negatives. Reuse compatible projections when representation and recipe allow. [B6](b6/README.md) records the interface and first-slice acceptance cases; C2/C7 already provide the baseline interoperability and synthetic replay evidence. Compile the unified acquisition/recruitment ontology extension after consolidating these decisions. No new service or experiment required here.

**Testing and data quality.** Use Hypothesis selectively as a development/CI dependency alongside existing fixtures and pytest, especially for properties of acquisition accounting, temporal publication and replay. Use W3C DQV as a conceptual reference for quality dimensions, metrics and measurements during ontology consolidation; no RDF runtime or general data quality framework is needed.

## D · Knowledge integration

- **D1** Experiment with making the ontology authoritative for selected domain definitions and constraints. PostgreSQL remains the operational system of record.
- **D2** Apache Ossie is the provisional choice for the experiment.
- **D3.1** Model listings and evidence in depth. Start with minimal to intermediate recruitment opportunities and modest employer information. Limit personal data to explicit facts useful for filtering, such as degree, grades and availability. Explore market intelligence on demand.
- **D3.2** Collect broadly. Persist a semantic field when it materially improves filtering, retrieval, joining or historical comparison. Preserve the evidence for questions left to the querying agent.
- **D3.3** Maintain competency questions that specify what the model should answer, including when the answer must remain unknown.
- **D4** Decide separately whether something has its own identity, needs persistence and can be matched across sources. Ask whether it changes independently, is shared, needs history or provenance, or supports a recurring query. Weigh matching feasibility and maintenance cost against a field or relationship.
- **D5** Prefer existing ohi → LinkML → PostgreSQL generation for verified structural constructs. See the [D5 probe](D5_GENERATION_PROBE.md). Defer custom compiler development. Test preservation of the constructs we actually use and require explicit diagnostics for unsupported semantics.
- **D6** Resolve identities conservatively. Preserve uncertain matches and the evidence behind accepted links. A listing and a recruitment opportunity can have different lifecycles.
- **D7** Evidence and history decisions follow below.
- **D8** Evolve incrementally around existing identifiers and data. Assess costs and benefits explicitly before considering a substantial rewrite. Migration mechanics remain open.
- **D9** Decide later which agent interfaces should be generated or checked against the ontology.

### D5 · Maintained PostgreSQL supplements

Keep Ossie → ohi → LinkML → generated DDL plus a separately reviewed [custom SQL layer](c1/supplements.sql). The [C1 register](c1/README.md) tracks regression cases, generated losses, project-specific constraints and retirement criteria. Use [hybrid property storage](c1/PROPERTY_DECISIONS.md) as the working default. Ask whether our understanding could change on unchanged evidence, then identify the smallest meaningful unit requiring independent revision. Keep listing-version subjects provisional. The [C2 experiment](c2/README.md) tests how to preserve interpretation context. Preserve the alternatives there.

## D3 · Deriving information requirements (20 December 2026)

**Agreed principle.** The domain ontology determines which knowledge Graduate Job Watch intends to represent. Formal transformation dependencies determine the intermediate information needed to produce that knowledge. Evidence preservation and agent access independently determine what else must remain available. Aim for coverage of current needs and extend the ontology as we discover new questions and counterexamples. Preserve historical interpretations when definitions change.

**Proposed method.** For each question specify the answer, what would make it unknown, and what evidence could change it. Work backwards from selected outputs through versioned mappings to required source fields and document context. A dependency graph is only as complete as those declarations. Test suspected omissions by removing or changing one input. An unsupported answer must remain unknown. Keep evidence that agents may need even if it has no dedicated extraction target.

### Listing competency questions · first draft for discussion

| ID | Question | What the answer must distinguish | Evidence or test |
| --- | --- | --- | --- |
| L1 | Which listings target 2027 graduates? | Explicit cohort, graduation window, start date and suitability inference | A 2027 start alone cannot establish who may apply. |
| L2 | Does this advert require a degree or a particular grade? | Required, preferred, conditional, alternative, explicit absence and unknown | Move identical wording between preferred and mandatory headings. Keep experience alternatives attached to their clause. |
| L3 | Can the role be based in Manchester? | Offered work location, possible placement, office mention, remote constraints | A company office alone is insufficient. Retain conflicting structured fields and prose. |
| L4 | When could I apply? | Stated opening, first observation, fixed deadline, rolling policy, early closure and current verification | No date extracted and explicit rolling recruitment must remain distinguishable. |
| L5 | Did this listing reopen? | Reappearance, confirmed reopening, new listing for a related opportunity and coverage gaps | Require evidence of closure and renewed acceptance for a reopening claim. Preserve the identity basis. |
| L6 | What compensation is advertised? | Base, bonus, currency, period, location, external estimates and unknown | A signing bonus must not become annual salary. |
| L7 | What does the work involve? | Cited responsibilities and query-time interpretation | An agent should be able to compare applied AI work without a stored subjective fit score. |

**First proposed test for L2.** In the retained Palantir Lever posting 15844944-fb69-4b57-9531-e988650b20c6, version fe42f68d-a0d9-425b-980b-3dc023d664eb, preserve each list heading alongside its ordered items and original field paths. Check that changing a heading can change modality without changing the recognised subject. An engineering background does not on its own establish a degree requirement. Compare with an explicit threshold and an experience alternative.

## D7 · Evidence and history

**D7.1 · Historical authority.** Keep comprehensive, authoritative history of what Graduate Job Watch observed. Reconstruct real-world events selectively, with evidence and scope for revision. For example, a listing missing from a complete feed on 6 November and visible on 18 November establishes a change in visibility. Whether applications reopened remains unknown.

**D7.2 · Time.** Distinguish when something applied in the world, when we observed it, when we recorded it and when we interpreted it. Record effective times only to the precision supported by evidence. An advertised deadline is a value in a claim. It does not tell us when the employer adopted that deadline.

**D7.3 · Retention.** Preserve enough original evidence for later inspection and reinterpretation. Maintain existing verbatim payload and wording guarantees. Decide what to retain for each new source type without requiring every transport byte to be archived.

**D7.4 · Evidence location.** Anchor citations to immutable versions. Use a JSON path, exact quotation, page or offsets tied to a specific representation as appropriate. Follow W3C Web Annotation selector conventions where useful.

**D7.5 · Meaning.** Separate observations, source claims, system interpretations and explicit human decisions. Persist useful structured claims selectively. Personal suitability judgments remain session-based. Existing owner authorisation rules apply.

**D7.6 · Provenance.** Trace each persisted semantic assertion to its evidence and the process that produced it, including the applicable rule or model version. Align with a small W3C PROV-DM subset. Versions and assertions are entities, collection and extraction runs are activities, and responsible people or software are agents. Use the meanings of used, wasGeneratedBy and wasDerivedFrom. Track supersession separately. No requirement for RDF, full PROV-O or an export service. SOSA/SSN, SEPIO and Wikibase are design references only. OpenLineage is deferred.

**D7.7 · Revision.** Preserve conflicting claims and corrections. Record what supersedes what and why. Recency alone cannot resolve a conflict. Reinterpreting unchanged evidence must not create a fictitious employer change.

**D7.8 · Transformation dependencies (Level 2 agreed).** Bind transformation inputs, outputs and relevant reference data to explicit ontology identifiers. Validate those references and derive a graph of potential dependencies for impact analysis. Keep the graph distinct from the evidence and versions actually used by an execution. A missing declaration can hide an affected computation. Fall back to broader review where coverage is uncertain.

Prefer ordinary Python and existing open tooling. Keep any project-specific binding small and replaceable. The object generator, binding convention and graph library remain open. D5 uses existing generators first, with fidelity checks.

**Level 3 · Explicit follow-up.** Reuse the declarations for execution planning, automatic capture of run provenance and selective recomputation. Preserve stable identifiers for transformations, versions and evidence so replay can distinguish historical outputs from later runs. Before relying on selective recomputation, compare it with full recomputation, including cases where a new rule recognises a previously missed value.

**Proposed Level 2 test.** Change a qualification taxonomy and check that qualification extraction and its downstream filters are flagged while an independent deadline parser is unaffected. Remove a referenced field and require validation to fail. A change to the shared description should flag both extractors.

**D7.9 · Uncertainty.** Distinguish missing evidence, incomplete collection, uncertain identity, ambiguous interpretation, conflicting claims and uncertain timing. Keep these distinctions available to agents.

**D7.10 · Historical replay (agreed).** For any cutoff within retained coverage, reconstruct the evidence and persisted conclusions available to Graduate Job Watch at that time. Use recording history to exclude later arrivals, corrections and identity decisions, even if their effective dates precede the cutoff. Preserve enough ordering information to resolve changes at the supported precision. Report historical gaps explicitly.

Support three separate questions.

1. What had we observed and what conclusions were current then, including advertised deadlines and the evidence behind them?
2. Given what we know now, what can we establish about that period? Distinguish subsequent discoveries from earlier observations. Identify coverage gaps and bound estimates of missed opportunities only where evidence permits.
3. What would today's extractor produce from the evidence available then? Keep replay results separate from historical decisions. This requires preserving original outputs, not reproducing arbitrary model executions or ephemeral agent conversations.

**Acceptance case.** Compare 30 daily sightings of one unchanged advert with sightings on days 1 and 30 and failed checks in between. The histories must remain distinguishable. For each source and scheduled window, distinguish positive sightings, absence from a complete in-scope absence-safe enumeration, inadequate coverage and no check. A sighting counts during a partial run. Missing historical receipts alone cannot establish that no check occurred. Repeated sightings establish visibility, not independent corroboration or continuous availability.

**Implementation remains open.** Prefer reusing immutable content and preserving run membership, scope and coverage losslessly. Compare simple per-run references against compression only after measuring storage, write volume and reconstruction cost. Accept additional implementation complexity where it buys verifiable replay. Do not assume historical data can be backfilled.

## C6 · Knowledge maintenance · accepted 20 December 2026

Use PostgreSQL and Apache Hamilton for the first implementation. Keep the existing Python transformation contracts. The [C6 replay](c6/README.md) supports starting with scoped recomputation. It tested correctness on a small SQL fixture. Production throughput and concurrent publication remain untested. Keep engineering effort available for extraction, entity resolution and retrieval.

- PostgreSQL holds authoritative evidence references, assertions, revisions, provenance and publication history. Version operational conclusions when we need to explain or replay what was published. Compute cheap, time-relative values on demand.
- Hamilton orders coarse Python transformations and identifies potentially affected computations. Application code selects affected subjects and records actual inputs and policy versions. Use D7.8 when coverage is uncertain.
- Reconsider if this approach misses corrections, fails replay or freshness requirements, burdens another subsystem, or requires excessive custom maintenance. Use a failing case or measured workload to compare alternatives. Consider Drools for complex justification and retraction, Datalog for recursive rules, pg_ivm for supported SQL projections and Feldera/DBSP for broader incremental workloads. These remain research options.

## B/C and D5 · Working preferences, 20 December 2026

**Expected inputs.** Support provider JSON, server-rendered HTML, embedded JobPosting JSON-LD and XML sitemaps for discovery. Within records, handle plain text, HTML fragments, entity-escaped fragments and ordered sections. Preserve original provider evidence, field paths and section boundaries. Keep directly supplied structured fields available alongside the text. Track any decoding and normalisation applied to the text used for annotations. Keep links as evidence. PDF, Office files, OCR and visual layout analysis are outside the first pass.

**D5 · Formal mappings first (Option 4).** Keep the UIMA document type system and Ossie domain ontology separately defined. Make the mappings explicit, versioned and validated. Declare input annotations and features, target concepts and relationships, interpretation steps and evidence references. A mention alone must never establish a requirement. For example, a preferred 2:1 and a required 2:1 can share the same classification code while producing different claims.

**Evolution.** Consider generating shared definitions where repeated changes demonstrate equivalent semantics. Revisit a unified ontology after observing how both models evolve. Judge the extent of Ossie adoption by semantic fit and what we want the ontology to govern. Tool maturity informs implementation effort. The generator route is provisional. Mapping implementation remains open.

**Evaluation.** Consider INCEpTION for inspecting automatic outputs and preparing reference examples. Evaluate extraction and evidence alignment. Human reviewer performance is outside scope.

## Apache projects by implementation phase

Working shortlist, 19 December 2026. The first pass covers a small end-to-end example. These candidates are replaceable. Defer standalone metadata tooling, Lucene and Solr. Keep the project's own provenance requirements in scope.

| First pass | Intended use | What to demonstrate |
| --- | --- | --- |
| D · Ossie | Describe a small domain model | Resolve a transformation's field references against it and reject invalid references. Verify generation with ohi and LinkML. |
| C/D · Hamilton | Represent Python transformation dependencies | Pass the D7.8 change-impact test. Check the mapping between Python parameters and semantic identifiers. |
| B · HTML and text | Process structured feeds and employer pages using representative stored examples | Verify section boundaries, decoding and citations across plain text, HTML and escaped HTML. |
| F/G · Arrow and Parquet | Export a fixed evaluation corpus with PyArrow | Run competing extractors against the same versioned inputs without querying live data. |
| C · UIMA (bounded comparison) | Test typed, span-based annotations on those same inputs | Compare evidence fidelity and integration cost with a simple Python representation before choosing a runtime. |

Use Nutch's revisit scheduling as a design reference for A. Start with PostgreSQL relationships and recursive SQL for persisted lineage. Keep the transformation graph distinct from actual evidence lineage. Evaluate the existing retrieval stack under E.

### Later candidates and reasons to revisit

- **A/B/C** — Nutch or StormCrawler for larger crawl frontiers, Tika if a source requires document formats beyond web content, OpenNLP for an additional extraction baseline. Revisit NiFi, Camel or Hop if integration workflows become difficult to maintain.
- **D** — Try AGE on a derived graph if recurring path questions are difficult to express or slow in SQL. Compare correctness, readability, query time and refresh costs. Consider Jena for formal RDF validation, TinkerPop for graph portability and Calcite for query compilation.
- **D/F** — Atlas and Gravitino for cross-system metadata management. Revisit alongside Level 3 only if needed. Level 3 itself remains a separate priority.
- **E** — Lucene or Solr for independent retrieval comparison after establishing a baseline.
- **F/G** — Airflow for workflow coordination, Iceberg or DataFusion for growing analytical datasets, Superset for dashboards and DataSketches for approximate aggregates. Kafka, Avro, Beam, Flink and Spark require a concrete event or scale requirement.

## M2 · First bounded acquisition implementation · 22 December 2026

[Implementation and qualification record](../ontology/m2/README.md). Preserve
the B3 original-byte/receipt split and B4 conservative coverage. Integrate
one opt-in HTTPX Greenhouse enumeration before adapting other providers or
scheduling; no independent crawler learner, network service, or new
authoritative evidence store. Record a receipt for every dispatch, retain
original bounded payloads before validation, and keep publication and
observation history in the existing source-locked transaction. Qualify
the actual PostgreSQL 17 publisher on the disposable Docker harness before
activation. Identity encoding, bounded 304 fallback and resource limits are
initial experimentally revisable choices, not ontology requirements.

## M3 · Persistent document analysis and actual computational dependencies · 22 December 2026

[Implementation and qualification record](../ontology/m3/README.md). Retain the
C2/C3/C4/C7/B6 contracts. Hamilton remains the dataflow executor; its actual
node kwargs determine versioned PostgreSQL artifacts and upstream edges.
Persist explicit reference values, source evidence, unresolved candidates
and supported claims. No new scheduler, inference service or independent
graph engine. Qualification and timing are the first mapping families;
an updated grade dictionary invalidates only qualification. Use additive
Ossie v0.3 and migration 0018. Preserve old interpretations and distinguish
a new extraction from a changed source observation; no automatic
supersession/closure/exclusion or owner/agent privilege changes.

## M4 · Shadow relational resolution · 22 December 2026

[Implementation, experiment and qualification record](../ontology/m4/README.md).
Retain C5's classical retrieval union and compare rules against rules plus
Jev on a single frozen candidate pair/relation set. Preserve scope including
unselected population, explicit two-version identity and actual upstream
M3 outputs in the existing Hamilton artifact lifecycle and PostgreSQL store.
Use bounded reference lexical scoring first, not a new persistent search
engine; measure before replacing with indexed retrieval. Three separate
identity questions, conservative abstention, explicit receipt and provisional
thresholds, no destructive merge, no transitive acceptance from pair paths.
Ossie v0.4 extends existing artifact/failure scopes; 0019 adds pair/pool FKs.
Use explicitly selected assessment versions for shadow reconciliation;
independent labelled recruitment pairs and paid inference remain separate
qualification steps. No change to owner/agent authority, production status
or existing scheduling.

## M5 · Retained replay and ordinary ontology-aware research · 22 December 2026

[Implementation, replay, evaluation and research contracts](../ontology/m5/README.md).
Reuse all five ATS sources' retained versions, without inventing captures or
unchanged historical observations. The original qualified-capture UIMA route
remains strict. The new explicitly selected retained-only route reuses the
same Hamilton artifact graph, formal claim mappings and actual dependencies.
Frozen bounded backfill on a separate restore first. Migration 0020 adds
read-only relation projections over existing ontology tables; optional
remote grants are separately approved. Keep current SQL/BM25 and optional
pgvector RRF retrieval; no separate agent framework. Evaluate extraction on
retained evidence and retrieval on a judged frozen pool. Separate
evidence-reference and interpretation-recorded times, explicitly unknown
legacy insertion time, no inferred supersession.

The [M4 held-out experiment](../ontology/m4/er/RESULTS.md) favoured Jev over
weighted similarity (83–84% correct vs 59% on 125 hard pairs; zero observed
false merges, not a population estimate). Rules+Jev matched Jev alone.
*(Superseded on 26 December: a [stricter evaluation](../ontology/m6/er/RESULTS.md) found the M4 baseline too weak to show that Jev was better. Spending is on hold.)*
Use Jev as the preferred semantic comparison candidate, maintain provider
identity checks and shadow-only operation. Multi-city question semantics and
independently checked labels remain open; the delegated location rule is an
experiment label convention, not a production opportunity definition.
No new paid inference or automatic merge in M5. Defer crawler expansion,
remaining capture adapters and learned blocking; retain classical candidate
generation and reconsider indexed implementation when the reference population
guard/latency becomes a practical limitation.

## M6a · Employer population and registration · 23 December 2026

[Decision and implementation](../ontology/m6/README.md); [PG17 qualification](../ontology/m6/qualification-pg17.md).
Accepted population construction is static / occasionally refreshed dataset
integration plus existing posting/directory discovery, explicit manual and
agent submissions. Common evidence-backed registration, separate canonical
identity and verified recruitment resources; no web-scale employer explorer
or autonomous discovery agent. Keep source-specific import adapters and
original provenance. Use Stapply UK postings/ATS inventories, pay gap and
GOV.UK organisations, visa sponsors lookup-only. No raw restricted datasets
in Git. Namespaced external identifier claims (not identity keys) and
employer-associated discovery outcomes are the minimal Ossie v0.5 changes;
operational registration/review tables do not create parallel canonical models.
Agent submissions do not imply an online write grant or authoritative identity.
Qualification registered 10,274 rows on a disposable restore. Backup failure
on populated ontology remains a production hold; group review/refresh work
and employer-board identity verification remain necessary.

## M6b · Exact addresses and provider coverage · 23–24 December 2026

[Decision and implementation](../ontology/m6/M6B.md); [PG17 qualification](../ontology/m6/qualification-m6b-pg17.md).
Explicitly selected standards-only Workday: mandatory sitemap + up to 50
frozen UK posting links from dataset registrations, with live first-party
JobPosting JSON-LD and original registration provenance. No undocumented
pagination; positive-only coverage. Add SmartRecruiters via documented public
Posting API, also positive-only; defer Oracle/SuccessFactors. Route exact
provider/board/region only, not company-name joins; resolve employer/official
site independently, enforce review and re-check disputes before activation.
The qualified offline routing of 10,274 registration rows yielded 3,652
distinct boards, 342 of 880 priority names from job links (not live coverage);
route postings before ambiguous inventory. No scheduling changes or relaxed
caps. Publication-safe [source feasibility](https://github.com/keremnv/grad-job-tracker/blob/66a21390bbacd845e156e7dbfa58b13705920a1d/docs/employer_sources/ACQUISITION_FEASIBILITY.md)
is available; record later measured exact routing separately.

## M6c · Focused discovery and recovery qualification · 24 December 2026

[Focused discovery implementation](../ontology/m6/M6C.md); [backup contract](../ontology/m6/BACKUP_RECOVERY.md);
[first PG17 CI result](../ontology/m6/qualification-m6c-pg17.md).
Implement employer-scoped Jev target/hub ranking, deterministic bounded
HTTPX/robots and pre-dispatch accounting, immutable capture/locators, scores
and choice receipts. Freeze explicit hosts/budgets; no browser fallback yet,
automatic source activation, learned crawler, new scheduler or domain ontology
entities. ATS outcomes enter M6a through derived evidence and existing review;
native JobPosting outcomes are candidates only. Reserve migration 0024 or
later for separately reconciled, as-yet unpublished identity branch. Do not
weaken late-dispute checking or exact-host policy without qualification.
The backup candidate preserves PostgreSQL's exact table inventory, binary
evidence and numeric values, and historical fingerprint verification. The
first full CI run failed three checks; corrected commit `320de41` passed
460 offline and 263 PostgreSQL tests (two opt-in real-model skips). The
standalone SQL rehearsal, independent populated-ontology recovery, and live
qualification still remain. Keep production unchanged.
See the [ordered continuation](ONTOLOGY_IMPLEMENTATION_STATUS.md) for
qualification, recovery, identity, acquisition coverage, and extraction and
retrieval quality. These decisions extend rather than reopen the earlier
architecture.

## M6d · Discovery yield · 25 December 2026

[Decision record](../ontology/m6/DECISIONS_M6D.md), decisions 1 to 26 with evidence; [handover](../ontology/m6/HANDOVER.md). Three change earlier positions:
keyword rules replace Jev as the default link ranking, because Jev found no more boards (133 against 131 of 229), and Jev stays optional.
A board's address may be guessed from an employer's name and website, but the name is never evidence: the board's own page must link back to that website, and review is still
required before routing. There will be no browser rendering on the server; the earlier Playwright fallback is not planned for discovery. Production is unchanged.

## M6e · One discovery run and an independent assessment · 25 December 2026

[Decision record](../ontology/m6/DECISIONS_M6E.md), 27 to 49, each marked approved, built or proposed. Built, not deployed: crawling, board checks and guessing share one plan, budget and evidence store; guesses come last;
finding one board does not end the default run; evidence is reported for each direction, and one-way evidence never activates a source.

**Proposed, not decided:** pause extraction, entity resolution and new claim types; require a writer and a reader for every new table; port the identity branch's review tiers instead of merging it; add Teamtailor next, as
the [independent evaluation](../ontology/m6/INDEPENDENT_EVALUATION.md) suggests; consider routing boards proven both ways without review; bring the ontology chain into `main` in reviewed steps. Reasons: [assessment](../ontology/m6/ASSESSMENT_M6E.md).

## M6f · Consolidation and crawler standardisation · 26 December 2026

[Decisions 50–57](../ontology/m6/DECISIONS_M6F.md) record the owner direction: preserve and evaluate the explicit knowledge model, pursue useful coverage and technically justified, measurable whole-project results, consolidate the linear chain in reviewed steps and assess Scrapy where it reduces maintenance. [Consolidation](../ontology/m6/CONSOLIDATION_M6F.md) starts with draft PR #8, without merging/deploying. [Offline Scrapy probe](../ontology/m6/SCRAPY_FRAMEWORK_PROBE.md): guarded 8/8 fixture parity, stock 6/8; no runtime switch. The M6e objections to unqualified backfill still apply, but proposals 40–41 are not adopted as general architecture policy. Retain manual review and production recovery/approval gates.

## M6g · Offline readiness and agent workstreams · 26 December 2026

[Readiness, evidence and decision statuses](../ontology/m6/OFFLINE_READINESS_M6G.md). Seven stacked review PRs prepared; all original migration blob IDs unchanged and qualification workflow independent of production. The ontology is retained by owner's direction, Scrapy may be investigated, and a Teamtailor RSS probe plus scoped semantic competency examples are experimental. No individual merge or production change approved. [Independent workstreams](../ontology/m6/AGENT_HANDOFF_M6G.md) are for offline continuation and independent feedback.

## M6g · Integrated evidence and review · 26 December 2026

The [integrated record](../ontology/m6/INTEGRATED_M6G.md) supersedes the four-workstream
handoff as the next-work list. The original layered architecture and explicit ontology remain.
Evaluate individual relations after integrated use. The direction is approved for development.
The implementation and experiments below are local. Release, access and collection decisions
remain separate.

- **Identity.** The owner retains the stricter one-way rule. The November owner-anchor proposal
  does not supply monitoring authority. M6e proposal 49 stays open. The ported gates, locked
  rechecks and late-dispute reporting are implemented. Defer the optional history migration
  until owner decisions and retry semantics are qualified separately.
- **Acquisition.** Retain the current crawler following the comparative replay. This closes the
  M6f replacement experiment for now. Unsupported systems and external domains are review
  evidence only. Teamtailor is an unrouted candidate. SuccessFactors is the next offline provider
  investigation. Live qualification requires separate approval.
- **Analysis.** Ossie v0.6 distinguishes sponsorship availability from modality, with versioned
  mappings and exact support. Proposed 0024 and read grants are independent decisions.
  Start with current listed priority/review versions. Preserve source history. The education branch
  is exploratory. Its observed yield is too low for a production claim.
- **Resolution.** Supersede the M4 preference for further Jev investment with a hold on spending.
  Keep semantic comparison in shadow. Indexed word candidates are optional. Evidence for
  distinct legal organisations, brands, groups, programmes, intakes and vacancies warrants a
  typed relationship study. No canonical merge or new domain tables follow from the benchmark.
- **Consolidation.** Retain reviewed increments and use the local #12 repair before #13.
  The packaged upgrade remains 15→23 with an application and agent release from one commit,
  exact backup rehearsal and a separately authorised maintenance window.

### M6g qualification and 0024 · 26 December 2026

The [qualification record](../ontology/m6/QUALIFICATION_M6G.md) supersedes the earlier
v23 ceiling and combined analysis proposal. The owner approved development preparation
of 0024. Package condition availability, modality and four evidence views. Keep the
separate agent SELECT grant subject to approval. Education remains an owner experiment
because the local wording often lacks an explicit cue and contains alternative paths.
Preserve the corresponding ontology concepts. Identity history remains an unapproved
0025 trial. The existing crawler, Teamtailor priority, SuccessFactors follow-up and
shadow-only resolution are confirmed. No additional Jev work is authorised.

### M6g · Hosted review and bounded provider check · 26 December 2026

The [release review](../ontology/m6/RELEASE_REVIEW.md) records the owner's approval of
the development pushes, hosted checks and the seven-host Teamtailor experiment.
The repaired #12 passed its hosted checks. Retain the existing crawler and its
actual-item offset rule. The saved-page probe now follows that rule. The first
observation confirms the reader's field and pagination contract on the sample.
The second observation tests stability. Keep Teamtailor unrouted, with no absence
authority. SuccessFactors remains next under a separate scope. Education and ER
remain experimental. Neither model spending nor production access is authorised.

### M6g · Consolidated mainline · 26 December 2026

The owner approved the nine development merges and a full offline rehearsal on the
dated archive. The [mainline receipt](../ontology/m6/MAINLINE_M6G.md) replaces the proposed
sequence as the current status. Migration 0024 is packaged. The separate grants, identity
history and activation remain gated. Preserve the current crawler and explicit ontology.
The Teamtailor experiment establishes positive evidence only. Keep education and entity
resolution experimental. Neither a review candidate nor a semantic score supplies authority
for canonical identity or monitoring. The remaining production gates apply to the final
application and agent runtime together.

### Ontology v0.1 · 27 December 2026

The owner named the first operational capability release Ontology v0.1 and agreed
to prepare two collection windows subject to measured safety. Preserve the
application release line and the original evidence architecture. The
[versioned roadmap](../ontology/releases/README.md) supersedes M6g sequencing.
[Acceptance](../ontology/releases/v0.1/ACCEPTANCE.md) records the proposed limits
and independent human gates. The earlier approval covered development consolidation.

The local implementation routes one explicitly selected, monitored Greenhouse
source through the existing bounded capture path. A separate conditions-only
worker reuses durable artifacts and preserves prior versions. An explicitly selected
Workday source supplies retained sponsorship wording without claiming capture. Screening is a
work selection policy. The research grant proposal narrows the earlier two-role
proposal to the Research role alone. Four views expose claims, states, support
and interpretation history. A separate lineage view distinguishes captured members
from retained records. Access, deployment and timer installation await
separate approval. Education and ER remain experimental.

The [two-pass Teamtailor evidence](../ontology/releases/v0.1/TEAMTAILOR.md)
supersedes the pending observation. The sample supports short-term identifier
stability but yielded no screened candidates. The owner agreed to hold activation. Continue offline
SuccessFactors work under its own scope. Preserve separate decisions for identity,
human acceptance and monitoring.
