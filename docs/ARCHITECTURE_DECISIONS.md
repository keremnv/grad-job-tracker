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

**D7.8 · Open.** Which dependencies must be explicit to identify affected assertions when evidence, identity links, models or ontology definitions change?

**D7.9 · Uncertainty.** Distinguish missing evidence, incomplete collection, uncertain identity, ambiguous interpretation, conflicting claims and uncertain timing. Keep these distinctions available to agents.

**D7.10 · Open.** Which historical questions must survive compression? Test the following candidate before choosing tables or retention rules.

Compare 30 daily sightings of one unchanged advert with sightings on days 1 and 30 and failed checks in between. Both histories have identical first and last sightings and content. Can an agent recover, for any day and source, whether the listing was seen, absent from a complete in-scope enumeration, unobserved because coverage was inadequate, or never checked? A positive sighting still counts during a partial run. Repeated sightings establish visibility, not independent corroboration of the advert's claims. Historical gaps must remain explicit.
