# Graduate Job Watch architecture decisions

19 December 2026 · Working register

This records design intent alongside [the operating principles](ARCHITECTURE_PRINCIPLES.md). It does not change production policy, describe a completed migration or authorise implementation. D7 is agreed in direction except where marked open. The other entries preserve the working positions and questions we need to revisit.

## A–G register

| Area | Working direction | Outstanding question |
| --- | --- | --- |
| A · Source discovery | Keep discovery non-agentic. Investigate focused crawling, prioritisation and adaptive revisits. | How much additional coverage does each strategy buy per request? |
| B · Acquisition | Preserve reproducible evidence of enumeration, coverage and failures. | What can we reliably collect across ATS feeds, ordinary websites and documents? Where do we need source-specific wrappers? |
| C · Extraction | Extract facts needed across the corpus. Leave contextual interpretation to agents at query time. | Compare rules, conventional models and decision models such as Jev on concrete B and D tasks. |
| D · Knowledge integration | Experiment with explicit ontology constraints over the existing PostgreSQL system. | See D1–D9 below. |
| E · Retrieval | Retain SQL, FTS and BM25. Keep vectors optional and complete hybrid retrieval and evaluation. | Which queries improve enough to justify extra cost? |
| F · Infrastructure | Retain current operations. Evaluate additional AWS services and Apache technologies against measured needs. | Which bottleneck warrants a change? |
| G · Evaluation | Define baselines, representative agent questions and regression cases alongside each capability. | Build a reference set with expected answers and supporting evidence. |

## D · Knowledge integration

- **D1** Experiment with making the ontology authoritative for selected domain definitions and constraints. PostgreSQL remains the operational system of record.
- **D2** Apache Ossie is the provisional choice for the experiment.
- **D3.1** Model listings and evidence in depth. Start with minimal to intermediate recruitment opportunities and modest employer information. Limit personal data to explicit facts useful for filtering, such as degree, grades and availability. Explore market intelligence on demand.
- **D3.2** Collect broadly. Persist a semantic field when it materially improves filtering, retrieval, joining or historical comparison. Preserve the evidence for questions left to the querying agent.
- **D3.3** Maintain competency questions that specify what the model should answer, including when the answer must remain unknown.
- **D4** Decide separately whether something has its own identity, needs persistence and can be matched across sources. Ask whether it changes independently, is shared, needs history or provenance, or supports a recurring query. Weigh matching feasibility and maintenance cost against a field or relationship.
- **D5** Defer direct compilation versus a LinkML intermediary. Test preservation of the constructs we actually use and require explicit diagnostics for unsupported semantics.
- **D6** Resolve identities conservatively. Preserve uncertain matches and the evidence behind accepted links. A listing and a recruitment opportunity can have different lifecycles.
- **D7** Evidence and history decisions follow below.
- **D8** Evolve incrementally around existing identifiers and data. Assess costs and benefits explicitly before considering a substantial rewrite. Migration mechanics remain open.
- **D9** Decide later which agent interfaces should be generated or checked against the ontology.

## D7 · Evidence and history

**D7.1 · Historical authority.** Keep comprehensive, authoritative history of what Graduate Job Watch observed. Reconstruct real-world events selectively, with evidence and scope for revision. For example, a listing missing from a complete feed on 6 November and visible on 18 November establishes a change in visibility. Whether applications reopened remains unknown.

**D7.2 · Time.** Distinguish when something applied in the world, when we observed it, when we recorded it and when we interpreted it. Record effective times only to the precision supported by evidence. An advertised deadline is a value in a claim. It does not tell us when the employer adopted that deadline.

**D7.3 · Retention.** Preserve enough original evidence for later inspection and reinterpretation. Maintain existing verbatim payload and wording guarantees. Decide what to retain for each new source type without requiring every transport byte to be archived.

**D7.4 · Evidence location.** Anchor citations to immutable versions. Use a JSON path, exact quotation, page or offsets tied to a specific representation as appropriate. Follow W3C Web Annotation selector conventions where useful.

**D7.5 · Meaning.** Separate observations, source claims, system interpretations and explicit human decisions. Persist useful structured claims selectively. Personal suitability judgments remain session-based. Existing owner authorisation rules apply.

**D7.6 · Provenance.** Trace each persisted semantic assertion to its evidence and the process that produced it, including the applicable rule or model version. Align with a small W3C PROV-DM subset. Versions and assertions are entities, collection and extraction runs are activities, and responsible people or software are agents. Use the meanings of used, wasGeneratedBy and wasDerivedFrom. Track supersession separately. No requirement for RDF, full PROV-O or an export service. SOSA/SSN, SEPIO and Wikibase are design references only. OpenLineage is deferred.

**D7.7 · Revision.** Preserve conflicting claims and corrections. Record what supersedes what and why. Recency alone cannot resolve a conflict. Reinterpreting unchanged evidence must not create a fictitious employer change.

**D7.8 · Transformation dependencies (Level 2 agreed).** Bind transformation inputs, outputs and relevant reference data to explicit ontology identifiers. Validate those references and derive a graph of potential dependencies for impact analysis. Keep the graph distinct from the evidence and versions actually used by an execution. A missing declaration can hide an affected computation. Fall back to broader review where coverage is uncertain.

Prefer ordinary Python and existing open tooling. Keep any project-specific binding small and replaceable. The object generator, binding convention and graph library remain open. D5 compilation mechanics remain undecided.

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

## B/C and D5 · Working preferences, 20 December 2026

**Expected inputs.** Support provider JSON, server-rendered HTML, embedded JobPosting JSON-LD and XML sitemaps for discovery. Within records, handle plain text, HTML fragments, entity-escaped fragments and ordered sections. Preserve original provider evidence, field paths and section boundaries. Keep directly supplied structured fields available alongside the text. Track any decoding and normalisation applied to the text used for annotations. Keep links as evidence. PDF, Office files, OCR and visual layout analysis are outside the first pass.

**D5 · Formal mappings first (Option 4).** Keep the UIMA document type system and Ossie domain ontology separately defined. Make the mappings explicit, versioned and validated. Declare input annotations and features, target concepts and relationships, interpretation steps and evidence references. A mention alone must never establish a requirement. For example, a preferred 2:1 and a required 2:1 can share the same classification code while producing different claims.

**Evolution.** Consider generating shared definitions where repeated changes demonstrate equivalent semantics. Revisit a unified ontology after observing how both models evolve. Judge the extent of Ossie adoption by semantic fit and what we want the ontology to govern. Tool maturity informs implementation effort. The compiler route and mapping implementation remain open.

**Evaluation.** Consider INCEpTION for inspecting automatic outputs and preparing reference examples. Evaluate extraction and evidence alignment. Human reviewer performance is outside scope.

## Apache projects by implementation phase

Working shortlist, 19 December 2026. The first pass covers a small end-to-end example. These candidates are replaceable. Defer standalone metadata tooling, Lucene and Solr. Keep the project's own provenance requirements in scope.

| First pass | Intended use | What to demonstrate |
| --- | --- | --- |
| D · Ossie | Describe a small domain model | Resolve a transformation's field references against it and reject invalid references. Keep the compiler choice open. |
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
