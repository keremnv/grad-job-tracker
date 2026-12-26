# M6b — route employer registrations to acquisition sources

Implementation candidate on top of qualified M6a (`52e01be`). No production
writes, network collection, paid inference, new scheduler or monitoring changes.
This does not supersede the M6a qualification report.

**Qualified on PostgreSQL 17.11 with four corrections:** [qualification-m6b-pg17.md](qualification-m6b-pg17.md).

## Decisions

* The source population remains static datasets and explicit registrations.
  Route exact ATS board addresses, never join postings to boards by company
  name. A syntactic address is not a verified employer identity.
* Workday remains published-standards-only. No undocumented CXS endpoint.
  Supplement the sitemap with bounded, exact-site UK posting leads from
  immutable dataset registrations. A data lead enters the acquisition plan,
  not the vacancy knowledge base. Fetch its actual first-party JSON-LD.
* SmartRecruiters is the next adapter, based on its [documented public
  Posting API](https://developers.smartrecruiters.com/docs/endpoints).
  Oracle and SuccessFactors remain deferred. Both Workday and SmartRecruiters
  are positive-only; no missing-item closure inference or widening automatic
  activation policy. Objective enumeration and evidence completeness remain
  separate from absence safety.
* Reuse the existing employer, discovered board, source, collection run,
  posting/version and retained-analysis machinery. No learned discovery or
  new identity model. M4's Jev listing-match experiment is a separate concern.
* One new operational relation, `employer_registration_board_links`, joins
  immutable registrations to exact-scoped discovered boards, with routing
  policy and recording time; inserts are collector-only, owner reads only.
  It is not a new canonical ontology entity or a verified identity assertion.
  No synthetic acquisition runs/captures or discovery outcomes are invented.

## Integration

```text
dataset / posting / explicit candidate registration [M6a]
  └─ exact provider URL / qualified board address [M6b]
     └─ discovered_boards ← immutable registration_board_links
        ├─ independent official-site check + existing canonical/reviewed identity
        │  └─ owner stages candidate source → endpoint check → owner activation
        ├─ existing eligible four-provider auto-activation (stricter identity gate)
        └─ existing monitored Workday source → frozen UK posting lead plan
             └─ sitemap + exact first-party posting details
                  → normalised posting/version → retained evidence → existing analysis
```

Use explicit development connections, never the production host for this
qualification. The APIs are deliberately opt-in and bounded:
`source_registration.route_batch(dev_collector, registration_ids)` (max 500)
and `route_registration` for a single row. Report reused, routed, unresolved,
conflicting-scope counts. Unresolved records remain registrations; do not
guess company domains. Workday keys preserve career site casing; the existing
case-insensitive posting namespace cannot represent two scope-conflicting
boards, so defer instead of rewriting. A registered source fixes the spelling, because
datasets often lower-case it. For Greenhouse and Lever, slug-only
hints lack a region and are not routed. A Workable /j/ URL alone lacks the board.

`verify_routed_board(dev_collector, board_key, get_bytes=approved_transport)`
is an explicit identity-check path; no direct fetch of arbitrary dataset
website hints. It reuses the existing static verifier and stores its summary
receipt only (not a raw M2 capture). Exact ATS URL/region corroboration replaces
substring matches and bare sample IDs. Cross-host redirects are not accepted
as independent official-site evidence. Official/verified careers host matching
is exact (ignoring www); subdomains and separate careers portals can require
manual review. The existing hosted-link heuristic is not a proof of legal
identity. Before any live verification of arbitrary web domains, qualify the
transport's public-address and redirect guards.

`stage_verified_board(dev_owner, board_key, employer_id=expected,
actor=explicit_actor)` never changes a source to monitored. It requires
verified first-party link evidence and a consistent employer association.
For an existing employer, use exact normalised name + independently verified
canonical careers host, or a latest accepted registration review with that
host corroborated. A reviewed employer with no canonical careers URL must
have a reviewed website hint corroborated independently. Ambiguity, disputed
reviews, collisions without domain proof and unknown dataset identities defer.
Existing non-registration first-party directory discovery can still create
a new employer through its previous deterministic gates, but not reuse by
slug alone. Workday/SmartRecruiters use the explicit owner staging and standard
endpoint-validation path, not automatic source activation. Existing M6a
per-row registration review remains; grouping work is not part of this slice.

## Workday

Request version `workday:sitemap-jsonld-dataset-leads-v2`. Each publish run
freezes up to 50 distinct UK posting IDs, prioritising early-career titles
and recent observations; no learned selection or semantic suitability score.
Sitemap is still mandatory. Deduplicate overlaps by native posting ID, prefer
the sitemap route when both sources have it. Added links must identify the
exact configured tenant/instance/site, and their live job pages must carry
valid schema.org JobPosting evidence. The existing safety limits and rate-limit
failure behaviour apply; failed lead pages are counted separately from sitemap pages. Old v1 retained raw records remain replayable. Added
lead records carry `registration_id` rather than claiming `sitemap_url`;
the publisher checks that ID and URL against the frozen run plan. Coverage
reports number of sitemap URLs, offered leads, added lead IDs, positive
supplemental results and original completeness indicators. The 100-URL
sitemap cap is assessed on sitemap URLs alone. Unobserved jobs remain unknown,
not closed. Leads are a bounded supplement, not exhaustive historical replay
or a guarantee of recovering uncaptured jobs. They can go stale and need
future operational measurement.

## SmartRecruiters

Separate public enumeration and posting-detail requests, using local derived
URLs rather than following untrusted refs. Bound 50 postings per page,
500 per board, 0.5s delay between calls; reject inconsistent offsets/totals,
duplicates, foreign company/ID, bad apply URL or missing details. Retain the
parsed summary and detail independently within the native record. Structured
titles and source fields, description, qualifications and other documented
sections are available to the M3 retained document projection, material
comparison, replay, and the existing retrieval layer. Unknown extra fields
remain in native evidence. No API keys, private recruitment API, or application
actions. Live API compatibility (including apply URL variants), coverage,
rate/cost and average board size need a bounded pilot; the strict first pass
may decline otherwise valid variants. The adapter uses the existing
parsed-native collection path; complete raw HTTP capture for all providers
is not implemented by M6b.

## Qualification and rollout

* Local expanded offline suite: 444 discovered, 438 passed, 5 skipped, and one
  inherited Unix-socket test was blocked by this environment (PermissionError).
  All nine added offline tests passed. No source tests were edited to suppress this.
* Run full offline tests and `scripts/test_postgres.sh` on the normal PG17.11 /
  pgvector 0.8.7 disposable target. New PG tests cover exact routing/replay,
  cross-region conflict, role restrictions, reviewed identity, frozen lead
  plans, positive-only publication and SmartRecruiters replay. They have not
  been executed against PG17 here.
* Rehearse all 22 migrations and 12 SQL rejections; local partial PG16 mode
  applied 20 migrations (0004 and 0014 excluded), all 12 rejections passed.
* Route the previously qualified disposable dataset snapshot; report valid
  board count by provider/region, duplicate registrations, unresolved address
  and scope conflicts, exact evidence trace, and before/after source count.
  Do not import into production or automatically activate boards.
* Later bounded live experiment after authorisation: use known verified
  boards, compare Workday sitemap vs sitemap+leads (unique confirmed jobs,
  waste, cap/latency, no closure), check SmartRecruiters against its official
  pages and record coverage. No unsupported provider API usage.
* The unpublished `feat/m2-identity-verification` branch is not available
  here. Reconcile its overlapping intent and renumber its migration to the
  next unused number after 0022; do not merge conflicting gates blindly.
* The known M6a backup/fingerprint failure for populated ontology tables
  remains a **production blocker**. Refresh deduplication, grouped employer
  review, and a restore preserving existing owner records are also outstanding.
  Do not deploy or use the production DB to qualify this candidate.

Next M6c: connect the static employer population, exact board registry and
bounded Jev-guided employer-site discovery to the acquisition ontology and
evidence pipeline. No independently trained crawler, distillation, web-scale
employer search or new learning subsystem.
