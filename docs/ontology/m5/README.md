# M5 — retained-data replay, historical research, evaluation

Status: qualified on PG17/pgvector and rehearsed on all 11,070 retained versions
of a disposable restore ([results](qualification-pg17.md)). Extraction is still too
narrow to justify a production backfill.
Do not deploy, apply production grants, collect live pages or use paid inference
under this milestone.

## Scope and boundaries

- All five existing ATS collectors retain source values in **posting_versions**.
  The M3 analysis graph now accepts an explicit retained-record route. The
  original qualified-capture route still requires exact M2 capture membership.
  Source records remain authoritative; no invented HTTP body, new observation,
  source timestamp, or reconstructed membership. A legacy index description
  is not a native response. Reuse its explicit inline value or exact recorded
  SHA-256 text reference, not other descriptions in its archive.
- Greenhouse `/content`; Ashby HTML or plain fallback; Lever plain/HTML base
  plus explicitly separate list title/content and additional fields; Workable
  representative widget description; Workday `/json_ld/description`.
  Each block records its real JSON pointer in the retained object. Plain text
  is never interpreted as markup. Distinct field and heading scope stays
  visible; original HTML offsets are not claimed. Workable grouped secondary
  location descriptions and extra provider fields (salary etc.) are not yet
  projected. Structured provider date fields remain direct field evidence,
  not automatically mapped to deadline claims.
- Use one versioned Hamilton graph and Cassis XMI, no new ontology concepts or
  compiler. M5 is a source adapter, a physical index/read projections and
  an evaluation harness over the existing Ossie v0.4 concepts. M4 pair
  resolution remains separate; no automatic identity merge.
- All interpretations have actual execution and recorded timestamps. A new
  interpretation of an older advert is not a historical interpretation
  created at advert observation time. Retain old mapping artifacts and claims.
  M3 hashes code files conservatively; changes in the M5 runtime/projector
  cause new invocation IDs even on an unchanged M3 capture. Within one code
  revision, actual dependency reuse and grade dictionary selective
  invalidation are preserved.
- Migration 0020 adds read projections and one history index, no new table,
  owner write, scheduler, paid model, crawl, or inference service.
  Existing online roles gain **no new grants by default**. The separate
  `sql/postgresql/analysis_research_access.sql` is an opt-in, reviewed public
  research-only deployment step after owner approval. No raw payloads, agent
  private judgments, applications, notes, CAS or resolution model receipts
  are granted. Candidate envelopes are untrusted public source-derived data.

## Historical replay on a disposable restore

1. Restore an approved compatible development snapshot, with no collector,
   deployment, production credential or schedule. Reconcile pre-existing
   counts/digests; apply migrations there only.
2. Freeze explicit version IDs, evidence digest and route. Select
   `qualified_capture` only when the M3 capture loader can validate the
   exact source member; all older evidence uses `retained_only` explicitly.
   A failed capture validation must not silently fall back. No default
   population or unbounded writer is provided.
3. Under the local collector identity in that restore, call
   `jobwatch.analysis.postgres.replay_retained_versions(collector, manifest)`
   in batches of at most 500:
   ```json
   [{"version_id":"<uuid>","evidence_sha256":"<sha256>","route":"retained_only"}]
   ```
   The whole batch is checked against immutable digests before writes. Each
   version is individually committed through the existing artifact lifecycle.
   Keep the frozen manifests and receipts outside Git; rerun to resume.
   Do not bypass the source loader by invoking publication with hand-built
   records. Record failed/unavailable sources and branches separately; zero
   candidates is not evidence of absence.
4. Compare source bytes/digests, source/owner rows, observation counts,
   claims, supported spans, failure reasons, execution counts, wall time and
   storage before/after. Rerun an identical batch and verify no new documents,
   claims or artifacts; change only grade codes and check selective execution.
   Scale from 100 diverse versions to all retained versions only on the restore;
   monitor disk/CPU. Preserve prior interpreted versions, including disagreements.
5. Only after qualification and review of cost/coverage decide whether and
   how to run a full production backfill. No production run is authorised here.

## Agent retrieval: ordinary SQL, existing search and inspect_evidence

`research_version_history` provides retained version evidence time and its
basis. `research_listing_analysis` exposes execution/coverage/revision
metadata; `research_analysis_envelopes` exposes the exact candidate envelope
as text (large envelopes subject to the existing tool response cap).
`research_listing_claims`, `research_claim_support`,
`research_claim_supersessions`, `research_listing_observations` and
`research_analysis_failures` make corresponding ontology data queryable.
No custom query DSL, graph search or LLM orchestration. SQL schema discovery
and existing MCP tools already support this; no extra endpoint or tool needed.
Continue indexed lexical retrieval, optional vector + ordinary RRF only.

[Example SQL](research_queries.sql). Two independent cutoffs:
- Evidence before a date: only retained version reference times <= cutoff.
  Legacy row/scan/commit reference is explicitly not guaranteed a fetch time.
  This is not a reconstructed history of current listing status.
- Interpretations recorded before a date: additionally constrain assertion
  `recorded_at` and, for envelopes, execution timestamp. To interpret old
  evidence now, use today's interpretation cutoff. This answers what recorded
  interpretations exist, not the exact full pre-M1 database transaction state:
  legacy posting_versions lack a definitive insertion timestamp. Do not
  interpolate missing snapshots or assume unchanged sighting/missing closure.
  Explicit supersession edges apply only when both assertions belong to the
  selected recorded-time interval. Mere newer extraction isn't supersession.

A 2:1 claim is a source-grounded interpretation, not the user's eligibility.
Keep unsupported/missing or competing interpretation families in the retrieval
set for agent investigation; don't turn NULL into an exclusion condition.

## Evaluation

Pilot exports must remain private and contain only approved public source
versions; no owner fields/private application data. For a bounded sample of
retained evidence the exact export row order is:
```sql
SELECT v.id::text,p.provider,v.origin,p.board,p.native_id,s.region,
       v.evidence_sha256,encode(v.evidence,'base64'),v.observed_at::text
FROM jobwatch.posting_versions v JOIN jobwatch.postings p USING(posting_key)
JOIN jobwatch.sources s ON s.id=v.source_id
WHERE octet_length(v.evidence)<=16000
ORDER BY md5(v.id::text||'gjw-m5-pilot-1')
LIMIT 4;
```
For stratification, add provider/origin filters before ordering. Export as
JSONL arrays. Run with the analysis extra:
```sh
python docs/ontology/m5/extraction_pilot.py PRIVATE_INPUT.jsonl PRIVATE_REPORT.json \
  --private-results PRIVATE_ENVELOPES.json
```
Optional independently adjudicated labels: JSON array of objects
`{"version_id":"...","evidence_sha256":"...","families":{"qualification":[["required","UK_2_1"]],"timing":[["closes","day","2027-01-31"]]}}`.
For a completely reviewed family with no positive use []; leave an incomplete
or unknown family absent or null. Report published/review/unresolved, exact
claim precision/recall and source/node failures separately. Do not treat all
unlabelled adverts as negatives, or treat model/author review as independent.
Inspect exact evidence spans and applicability scopes separately. Label on
held-out employers and time slices; freeze before comparing techniques.
[Initial pilot](PILOT.md).

Retrieval: `jobwatch.postgres.retrieval_evaluation.capture_pool(conn,task)`
runs existing fts, fts_symbol, candidate-set BM25 and full BM25 against a
single snapshot transaction; optional vector and hybrid require externally
generated query vector and actual embeddings, not installed inference.
Keep full BM25 off online host. Task is a dict with task_id, query, history
(bool), include_not_seen (bool); use the frozen blind judgement_pool with
version ID, SHA, posting key, grade (0/1/2 or null), and hide ranks from
reviewers. Inspect evidence, not screening. `score_pool(frozen, judged,k=10)`
reports nDCG, pooled recall and judged coverage for each same-pool arm.
Incomplete pool or unjudged top-k means unknown score, not an assumed negative. Pooled recall
is not corpus recall. Record coverage and latency; incomplete embeddings
must be reported; no inference cost assumed. Include exact-symbol,
conceptual, location/degree conjunction, historical and evidence-dependent
questions; assess structured/time SQL queries separately for correctness,
not against lexical ranking by forcing them into a search string. Compare
quality per task group, not just a single pooled mean. The real retrieval
benchmark still needs frozen independent relevance judgements.

## Qualification

See `validate_sql.py` for a disposable migration rehearsal and the repository
`scripts/test_postgres.sh` for the full PG17 integration qualification.
Run both; check M3/M4 and all earlier suites. Keep full real-data replay and
human judgement distinct from schema/integration tests.
