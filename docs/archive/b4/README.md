# B4 · Enumeration, coverage and ontology integration

21 December 2026 · Working decision for the first integrated slice

## Current formal model

[C1 recruitment ontology 0.1](../c1/recruitment.ossie.yaml) defines 20 entity types and nine value types. The [C1 validation/generation experiment](../c1/README.md) generated 28 tables including associations and nine enums; the SQL supplement and publication checks are necessary. [C7](../c7/README.md) exercised the ontology, UIMA/Cassis, Hamilton, PostgreSQL and as-of replay with synthetic inputs. This remains a proposal and experimental integration, not the production schema. The acquisition extension is recorded in architecture decisions but is not yet compiled into this Ossie file.

The current Observation entity is a per-listing projection. It requires a listing, window reference, outcome and recorded time, with optional run/coverage references, seen version and observed time. Visibility already distinguishes seen, absent_in_scope, inadequate_coverage and unchecked. Reuse these meanings. The run and coverage references are currently strings. Replace or validate them against existing operational identities in the acquisition module, and retain coverage from before a listing exists. Do not invent an advert for an intermediate page, source failure or empty board. The C1 Assertion subject currently remains a listing version; the later ontology consolidation must handle programme and employer announcements without artificial listings.

## Coverage contract

Every acquisition plan has an explicitly defined scope and policy/contract revision. Every run identifies the scope actually attempted, capture references, outcomes, counts where meaningful and termination reason. Separate these dimensions:

| Dimension | Example | Meaning |
| --- | --- | --- |
| Fetch and capture validity | HTTP 200, body truncated | Whether usable complete response evidence was acquired |
| Enumeration completeness | One validated complete Greenhouse board vs 100-record paginated Lever run | Whether the defined member collection was fully covered under a known contract |
| Member/field evidence completeness | Workday listing with missing description or deadline | Which discovered members were represented, and what evidence those representations contain |
| Absence entitlement | Certified absence-safe vs positive-only | Whether a previously visible member omitted from the run may become absent in that scope |
| Publication status | Published, failed, superseded | Whether the run changed the authoritative listing projection |

CoverageAssessment should reference AcquisitionRun, scoped Source/Resource or the scope of the run, and the versioned validation contract, with outcome, evidence references, reason and counts appropriate to the acquisition mode. The scope includes endpoint, collection/filters and provider contract, and must be comparable across runs before certifying absence. Keep provider-specific details alongside a small common representation. Reuse existing collection_runs and Workday coverage JSON when mapping implementation. A complete payload cannot prove a complete enumeration. An empty frontier or exhausted budget cannot certify a complete collection. Absence entitlement is a conservative deterministic result of contract validation and publication conditions, never a general confidence score.

## Preserve existing contracts

[Collection contract](../../POSTGRESQL_COLLECTION.md) and [current code](https://github.com/keremnv/grad-job-tracker/blob/main/src/jobwatch/postgres/collection.py) were inspected. Preserve the existing stricter rules initially:

- Greenhouse: single validated response with explicit integer total matching all source records, including intentionally skipped prospects, and no continuation marker.
- Ashby: single validated version-1 response without continuation marker.
- Workable: single validated full widget jobs list without continuation marker, under the existing adapter contract.
- Lever: only a first and sole response shorter than 100 qualifies. Preserve positive-only on multi-response enumeration, even if the last page is empty. Do not relax based on an assumed upstream snapshot.
- Workday: sitemap enumeration and individual JobPosting retrieval remain separately counted and positive-only. The sitemap is unverified as a complete vacancy collection. Keep gone/malformed/unavailable and complete/partial evidence distinct. Preserve the existing bound on tolerated failures and rate-limit/challenge refusal.
- General HTML and Jev exploration: publish supported positive observations only, subject to identity validation and existing authorised source rules. Do not infer collection-wide absence from missing links, pagination controls, scores or lack of findings. A known resource's HTTP status or explicit closure statement may support its own scoped claim.

## Visibility projection

| Run result for a previously observed listing | Listing observation | Last successful positive sighting | Application status |
| --- | --- | --- | --- |
| Positive member with supported identity | seen | Advance to recorded sighting | Requires separate evidence |
| Omitted from a published absence-safe comparable scope | absent_in_scope | Preserve | Unknown unless independently supported |
| Omitted in a positive-only/partial run | inadequate_coverage for the new check | Preserve | No change justified |
| Failed or blocked run | inadequate_coverage if relevant, no authoritative visibility change | Preserve | No change justified |
| Superseded run | Retain its actual evidence and coverage; no authoritative visibility change | Preserve | No change justified |
| Known planned window skipped | unchecked | Preserve | No change justified |
| Previously absent key reappears | seen | Advance | Reopening still requires explicit evidence of earlier closure and renewed acceptance |

An unrecorded past window is unknown. Do not materialise an observation for every known advert in every run if a truthful projection from scoped receipts and membership records suffices. Use native/provider keys scoped to the validated collection, before any relevance filtering. Retain old field values and assertions with their original time and coverage. Coverage of all advertised appointments at a board never establishes coverage of every opportunity at an employer.

## First-slice acceptance cases

Reuse existing publication fixtures and C7 as-of regression work; no new model or external service is needed for coverage. Add these cases when connecting the shared acquisition transport:

1. Complete empty board vs malformed or failed empty response.
2. Complete return of the same bytes vs valid 304 tied to the relevant prior representation.
3. One changed member, one omitted member, one changed filter/contract. Only comparable, validated absence-safe publication can revise visibility.
4. Multi-page feed with a missing continuation or duplicated page.
5. Workday sitemap at its cap, failed detail pages, a partial JobPosting and gone/no-JobPosting pages.
6. Jev budget exhaustion, keyword or semantic filtering, pages blocked/unvisited. No unsupported negative observation.
7. Out-of-order valid runs and newer failed runs; replay reproduces the published state at each cutoff.
8. A previously absent listing reappears without evidence of closure. Preserve history without claiming a reopening.

No additional experiment was run for this decision. The cases are integration acceptance requirements; the existing C7 synthetic replay already exercises repeat, failed, scoped absence and reappearance. Consolidate the formal acquisition module with the C1 ontology after B5/B6; regenerate and validate against the first integrated slice rather than treating individually proposed entities as committed physical tables.
