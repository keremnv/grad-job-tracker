# B6 · Acquisition-to-document-analysis interface

21 December 2026 · Working direction for the first integrated slice

## Boundary

Keep the previously tested [C2 document and annotation contract](../c2/README.md), [C3 mappings](../c3/README.md) and [C7 replay](../c7/README.md). B6 connects the newly designed capture/coverage layer to those contracts.

| Stage | Input | Output |
| --- | --- | --- |
| Acquisition/receipt | Request and returned representation | Immutable payload reference, request/resource/variant metadata, timing, capture and coverage records |
| Format-specific projection | Retained payload and interpretation metadata | Parsed source record and/or immutable text projection with original field/path references, ordered structural blocks and link occurrences |
| UIMA analysis | Versioned text projection and its mapping to the source | CAS/XMI with selected DKPro types and recruitment-specific annotations |
| Direct structured mapping | Validated explicit JSON/JSON-LD/XML fields | Versioned typed candidate claims and evidence locators |
| Semantic mapping | CAS, direct fields and shared context | Candidate domain assertions, unresolved mentions, scope checks and actual evidence links |
| Publication | Accepted candidates, source/identity constraints and authoritative coverage | PostgreSQL observations, versioned claims, revisions and current retrieval projections |

Hamilton orchestrates declared dependencies across projections, analysis and mapping. Ossie defines the recruitment and acquisition identities and semantic constraints. Retain separate formally validated document and domain schemas. Use ordinary existing JSON/XML/HTML parsing and DKPro selected structural types in Python Cassis; no new framework required. No PDF, OCR or visual-layout extraction in the initial slice.

## Input envelope and replay

The B/C interface is a versioned representation reference, not a new authoritative payload copy. At minimum provide:

- AcquisitionRun/FetchAttempt/CapturedRepresentation identifiers, source/resource identity, requested and final URL, representation kind (HTTP body, parsed source record or rendered DOM), immutable payload hash, length and relevant MIME/charset/content encoding.
- Referenced coverage assessment and observed/recorded timestamps, capture success/completeness, response metadata and validated provider scope. Use a previous representation only when a conditional receipt establishes the applicable variant/validator relation.
- A deterministic projection recipe/version and the resulting DocumentVersion identity. For HTML preserve relevant heading ancestry, ordered paragraphs, list items, link anchors and evidence locators. For JSON/XML preserve original field/path context and values. Preserve the original payload independently of the projection.
- CAS type-system version, explicit offset units and versioned source backreferences. Preserve Unicode and repeated blocks. Record unsupported format, decoding, projection and extraction failures separately. An annotation-free span may still be important evidence.
- Direct, unambiguous structured values may bypass CAS but must retain the same evidence and transformation identifiers. Resolve conflicts across text and structured fields explicitly. Route uncertain or unsupported interpretations to the review/unresolved record path.

A crawl or collection failure cannot create a synthetic listing. For supported but incomplete member evidence, publish positive observations within existing contract limits and flag missing fields. Do not interpret missing text or absence of a cue as a negative fact. A changed extraction recipe may create a new derived document or interpretation without implying the source changed. A repeated byte-identical response should reuse the compatible projection; identical bytes under different resource, interpretation metadata or recipe do not automatically mean a single version. WARC is archival interchange and is not the analysis input format.

Existing C2 exercised selected DKPro/Cassis XML round trips; C7 exercised synthetic integrated publication and revisions. The remaining proof is the real B-to-C adapter, including direct structured fields, mixed source types, complete/partial/missing inputs, preserved offsets, hierarchy, raw/derived identities, as-of replay and scope disagreement. Run these as first-slice acceptance cases, with ordinary fixture and property-based tests. Do not spin up a new research campaign.
