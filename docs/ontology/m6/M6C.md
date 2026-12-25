# M6c — employer-scoped Jev discovery (implementation candidate)

**Qualification update, 24 December:** all three failures from the first
disposable PG17 CI run were corrected at `320de41`. Regression suites pass:
460/460 offline, 263/265 PostgreSQL (two opt-in real-model skips).
See [both CI results and remaining qualification](qualification-m6c-pg17.md).
The standalone SQL, fingerprint and independent recovery rehearsals have since passed, with three
crawler fixes. The [live pilot](pilot-m6c-results.md) found 4 of 11 known boards with clean evidence and
$0.013 of model use; embedded boards and a stopping rule need work first. Do not deploy.
Direct source locators now preserve verified Unicode codepoint spans in
UTF-8-sig decoded HTML with ordinal/script selectors (no fabricated parent FK).
The local results below remain historical.

Base: qualified M6b, plus the ontology-aware backup candidate. Migration
0023 adds narrowly scoped collector insert grants and admits a new registration
source kind. No new ontology entities, tables, scheduler, or automatic
activation policy. The identity-verification branch remains unmerged; reserve
migration 0024 or later for its reconciliation.

## Chosen architecture

```
reviewed employer careers URL + explicit approved host scope
  -> immutable exploration plan
  -> bounded HTTPX/robots receipts and binary captures (M2 ontology)
  -> HTML document + exact anchor locators + link occurrences
  -> Jev-scored target/hub batches + best-first link-selection decisions
  -> ATS candidate-source outcome / native JobPosting candidate-source outcome
  -> explicit register_crawl_candidate (ATS links only)
       -> derived employer registration + document derivation + execution input
       -> existing owner review
       -> exact M6b routing to discovered_boards
       -> independent identity/endpoint checks + existing activation boundary
```

The implemented scorer follows the target/hub separation and priority formula
of [jevcrawl v0.2.0](https://github.com/RayenMlayeh/jevcrawl) and the
D1 pilot: constant parent relevance 0.5, hub weight .6, page weight .2, depth
decay .9. Reuse the existing Jev API client's explicit per-call reservation,
USD estimate, exact model check and private ledger, rather than the upstream
crawler runtime. The local HTML projection, nearby heading/text, bounded
24-link batches, wording, frontier and strict failure policy differ from the
pilot: its measured performance does not establish this integration's yield.
The pilot found consistent gains over MiniLM, but not a reliable gain over
keywords; it had too few employers with opportunities to establish significance.
No training, learning from crawl experience, distillation, or LLM-generated URLs.

## Plan and evidence

Default 24 total fetch attempts (including robots and redirects), 16 MiB
cumulative received-body budget, 2 MiB retained per response, 120s nominal time,
4 link depths, 72 retained anchor occurrences per document (ATS links have a separate limit of 72), 24 Jev batches,
$0.05 conservative estimated model budget and at least one second between
requests to a host. All values explicitly frozen with model/policy and the
employer name and canonical careers URL. Up to four exact approved hosts.
Neither redirects nor model scores expand the approved scope. The initial
host must match the employer's existing careers URL; additional hosts must be
explicitly approved by the operator, not inferred from DNS/HTML.

A reserved fetch counts before dispatch. Store bytes/metadata before parsing,
including bounded partial captures and failed receipts. No reuse of ambiguous
reservations or automatic retries. Each selected link references its exact
document/locator and scored batch. Persist the full bounded Jev question,
receipts (including failures), scored link IDs, selection-time frontier and
remaining fetch budget. A semantic score is **not** a selection probability.
Coverage always has enumeration not_applicable and absence_safe false; no
missing-item closure, vacancy publication, posting observations, or source
activation is inferred. Root requests have no selected-link decision.

An explicit handoff verifies the outcome is an observed ATS link from a
completed run with a complete capture. The registration projection uses the
frozen employer context (a hint, not proof), actual parent URL and capture
digest, and is linked to the parent document by both derivation and execution
input. It is idempotent even if the employer name changes later. It cannot enter
the existing scheduled board-check queue until an accepted owner review. The
M6b exact scope, official-site identity and endpoint/activation checks remain.

## Transport boundary

HTTPX fresh single-request clients, TLS verification, no environment proxies,
no cookies, no automatic redirects, exact approved HTTPS host, all DNS answers
checked for public addresses, with connection pinned to a vetted address and
original hostname supplied as Host and SNI. Redirect target is validated and
counted before dispatch. Denied robots, ambiguous responses, rate-limit/bot
failures and unsupported encodings are not bypassed. Query-bearing links can
be retained/fetched within scope if safe; recognized secret-like query keys
are rejected. Jev receives bounded public anchor/context and URL without query.
Robots rules follow RFC 9309, including merged groups, wildcards and longest
match. Redirected, oversized or unparseable robots files, and delays longer
than the plan's, defer the host instead of guessing. Hostname checks passed
over real local TLS; real DNS and network egress policy are not yet tested.

Limitations: request count is strict, retained bytes are bounded; actual
received bytes can exceed the remaining byte cap by a final transport chunk,
which is counted and terminates the run. DNS resolution and HTTP/model timeout
are not a hard interrupt of wall-clock duration. Avoid treating the provider
cost estimate as a billing guarantee. The first pass only interprets
UTF-8 HTML; script shells, unsupported formats, and missing anchors are
incomplete exploration. Playwright fallback remains a later explicitly
isolated/network-bounded transport; no browser use was added. Native
schema.org JobPosting documents are represented as candidate sources with exact
JSON-LD locators, not yet a new publishing adapter.

## Qualification

- Nine offline focused-crawler tests exercise best-first ranking, ATS outcomes,
  native JSON-LD detection, robots and redirects, DNS/IP pinning, exact host,
  partial captures, Jev failure and budget handling. Existing Jev entity matcher
  continues using the same API client (generalised from only same/different to
  bounded batches of at most 64 noul questions).
- Full local offline run: 459 tests; 453 passed, five skips, one inherited
  socket test blocked by this environment. No production or live model/web calls.
- Partial single-user PG16 migration rehearsal: 21 of 23 migrations (vector
  0004 and PG17-only 0014 omitted), 15 rejection checks passed. The SQL
  rehearsal exercises discovery/capture/evidence inserts and denial of
  edits/read access. It is not the PG17 integration test.
- Two disposable PG17 integration tests use the actual writer under the
  collector role, including captures, score receipts, candidate-only outcome,
  derived registration, owner review and M6b route. Run them along with the
  expanded backup/restore tests using the real Docker harness.

### Next qualification steps

1. Run `scripts/test_postgres.sh` with PG17.11/pgvector 0.8.7. Apply all 23
   migrations and run `docs/ontology/m6/rehearse_sql.py` against matching
   PostgreSQL binaries; verify complete capture/locator/dependency joins and
   no publication. Fix test or implementation errors in a qualification branch.
2. Run the new backup on a disposable nonempty ontology snapshot, preserving
   real owner-data shapes with synthetic values. Rehearse fresh and isolated
   restores; verify old-format compatibility. No production import.
3. If the existing pilot capture graph and labels are available locally, replay
   the new HTML projection/frontier with frozen score outputs where inputs
   match. Compare with keyword and D1 Jev arms at identical requests, counting
   robots. Otherwise report what cannot be replayed, not invented observations.
4. Before paid/live use, validate exact original TLS hostname through the pinned
   transport in an isolated test, robots rule coverage, actual page/media
   failure rates and source candidate routing. A separate explicit approved
   employer sample and model/request budget is required for live comparisons.
5. Keep Playwright, Oracle/SuccessFactors, native-HTML listing publication and
   identity branch reconciliation as separately scoped follow-ups, and
   continue static seed population qualification. No deployment or scheduler
   changes until backup and acquisition qualification are complete.
