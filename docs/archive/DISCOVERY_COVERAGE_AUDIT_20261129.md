# Discovery Expansion and Coverage Automation — Architectural Audit

**Date:** 29 November 2026 · **Code:** `main` @ `bc6286f` · **Production:** `i-0a21a9da641e3f22e` (`eu-north-1`)
**Method:** source reading; read-only SQL (`BEGIN READ ONLY … ROLLBACK`, `jobwatch_owner`) and journals via SSM; a small number of polite public GETs (Lloyds careers page, `lbg.wd3.myworkdayjobs.com` robots/sitemap/one listing/one job page, watchlist careers pages). No writes, deploys or configuration changes.

---

## 0. Headline findings

1. **The activation funnel has drained, and it can't refill for Greenhouse and Lever.** Every board that ever reached `verified_official_link` (11, all Ashby) is now monitored. The 43 remaining UK-relevant unlinked boards have **zero** paths to activation. Identity is checked once and never retried. Lever boards can never verify: 0 of 365 probed Lever boards yielded an official website.
2. **Probe prioritisation is effectively random for the backlog.** 90% of each run is "exploration" ordered by `hashtext(board_key)`. Only 4 of 12,486 unprobed boards carry a `uk_hint`. The watchlist is not used as a signal, although 9 watchlist employers have plausible boards sitting unprobed (e.g. `greenhouse:wise`, `ashby:red-gate`, `greenhouse:dvtrading`).
3. **Lloyds is invisible for structural reasons, not tuning ones.** It uses Workday (`lbg.wd3.myworkdayjobs.com`, 8 career sites). Its `Graduate_careers` site currently lists **16 schemes** (Software Engineer, Data Science & AI, Cyber Security) and `Undergraduate_careers` lists **29 internships**. No layer of the system can represent, fetch, validate or activate a Workday source.
4. **Workday can be supported through published standards.** `robots.txt` advertises one `siteMap.xml` per site. Job pages carry server-rendered schema.org `JobPosting` JSON-LD (`datePosted`, `validThrough`, `employmentType`, full description). The sitemap count matched the site's listing total (16 = 16).
5. **Latent bugs will stall automation as it scales:** a failed staged candidate permanently consumes the per-run activation cap; one HTTP 429 from *any* host aborts the whole probe run; deferral reasons are discarded before logging; deactivation safeguards exist in code but are never scheduled.

---

## 1. Existing implementations

| Area | Implementation | State |
|---|---|---|
| Directory ingestion | `discovery/directory_discovery.py` `fetch_directory` + `postgres/directory_discovery.py` `sync_directory_boards`; weekly `jobwatch-discover-refresh` (Sun 04:00) | Live. Single upstream: `kalil0321/ats-scrapers` CSVs (GH/Ashby/Lever). Identical bytes (904,973) on 25 and 29 Nov, so upstream is static. 162 rows skipped as invalid slugs. |
| Board probing | `probe_ats_board`, `run_discovery_cycle`, `select_probe_batch_prioritized`; `jobwatch-discover-probe` 03:30/11:30/19:30 | Live. 100 boards per run, sequential, about 60–110 s per run. |
| Identity check | `verify_board_identity` (hosted page → official site → static-HTML backlink) | Live, but only for `active_uk_relevant` + `not_checked`, at most 15 per run, never retried. |
| Candidate vacancies | `postgres/discovery.py` `record_discoveries` → `discovery_candidates` + immutable snapshots (0011) | Live; 228 candidates. |
| Auto-activation | `postgres/auto_activation.py` stage (owner) → validate (collector) → activate (owner), chained by `OnSuccess=`, daily 04:50 | Live; 11 activations 26–29 Nov, all Ashby. |
| Deactivation | `evaluate_deactivation_candidates`, `deactivate_auto_source`, `reactivate_auto_source` | **Code only; not scheduled.** |
| Targeted investigation | 0013 `investigation_requested_*` + agent-evidence `board_key` references | Live; 6 requested, 0 pending. |
| Conditional GET | 0014 `last_etag`/`last_304_at` | Live; 0 hits recorded (no re-probes are due yet). |
| Workable | provider in schema/feeds; widget collector | Collection live (5 sources); unattended Workable-wide polling disabled by policy. |
| Workday / SuccessFactors / iCIMS / Avature | — | **None.** Mentioned only as out of scope in `docs/ATS_WIDE_DISCOVERY_FEASIBILITY.md` and `docs/DISCOVERY_EXPANSION_ROLLOUT.md`. |

## 2. Current pipeline map

```
GitHub CSV directories ──weekly──▶ discovered_boards (13,749; source_id NULL for 13,717)
                                         │  probe 3×/day, 100 boards, 90% hash-random exploration
                                         ▼
               probe_status: unprobed 12,486 · active_non_uk 1,035 · empty 156 · active_uk_relevant 54 · dead 16 · error 2
                                         │  UK postings screened by filtering.screen()
                     ┌───────────────────┴──────────────────┐
                     ▼                                      ▼
     discovery_candidates (priority/review)     identity check (once, ≤15/run)
                                                 verified 11 · hosted_link_only 20 · js/blocked 23
                                                            │ verified only
                                                            ▼
                         auto-stage → sources(candidate) → auto-validate (check_endpoint, absence_safe)
                                                            → auto-activate → sources(monitored)
                                                            ▼
                                     daily collect 06:15 → postings / posting_versions
```

Production counts (29 Nov, ~12:00 UTC): 37 monitored sources (26 manual + 11 auto); 2,854 listed postings; 63 employers (37 `listed_in_feed`, 24 `unverified`, 1 `open`, 1 `opening_later`). **None of the 24 `unverified` employers has any source.** They are the manual watchlist from `config/employers.json`, not failed activations.

## 3. Migrations, jobs and operational limits

- **Migrations touching discovery:** 0008 (Workable, `discovery_candidates`), 0010 (`discovered_boards`), 0011 (candidate evidence fidelity), 0013 (investigation columns), 0014 (ETag, candidate FTS).
- **CHECK constraints that hard-block new providers:** `sources.provider IN ('greenhouse','lever','ashby','workable')`; `discovered_boards.provider` and `board_key` regex limited to the same four; `region IN ('global','eu')`.
- **Unit limits:** discover-probe 192 MB / 30% CPU / 20 min; refresh, stage, validate and activate 128 MB; collect has no memory cap, 45 min. Host: 1.8 GiB RAM, no swap, about 1.1 GiB available; disk 59% (4.4 GB free).
- **Probe budgets** (`run_operation.py`): `max_boards 100`, `max_requests 220`, `max_bytes 32 MiB`, `verify_limit 15`, `delay 0.35 s` (Lever ≥1 s, GH/Ashby ≥0.25 s), exploration 0.90. Steady state (<500 and <5% unprobed): 20 boards, exploration 0.40.
- **Observed throughput:** about 300 boards/day; the last 14 runs used 48–127 requests and 33–109 s. One run stopped at `max_bytes_reached` and one at `rate_limited_429`. **Bytes are the binding budget.** Greenhouse's second `?content=true` fetch makes UK boards expensive (18.5 MB for 59 boards in the latest run).
- **Backfill ETA at the current rate:** 12,465 / 300 ≈ **42 days**. Observed UK-relevant yield is 54 / 1,263 probed ≈ 4.3%.
- **Activation policy defaults:** at most 60 monitored boards, 6,000 listed postings, 500 per board, 3 activations per run. Fleet now 37 / 2,854. At about 2–3 activations a day, the 60-board cap would be reached within roughly two weeks of a refilled funnel.
- **Observability:** run summaries go to CloudWatch Logs as allowlisted counters. There are no metrics or alarms for discovery throughput, activation, 429s or backlog. Peak memory per run is not recorded.

## 4. Workstream 1 — Directory probing: answers to the brief

| Question | Finding |
|---|---|
| How boards enter | Only from the three GitHub CSVs, weekly. No other entry path (watchlist, agent evidence and owner input can only *flag* existing rows). |
| How work is scheduled | Three systemd runs a day. A durable queue already exists in effect: state lives in `discovered_boards` and selection is a deterministic SQL query under an advisory lock. **No in-memory queue or new queue table is needed.** |
| Are all 12,545 eligible? | Yes: 12,465 unprobed boards are eligible now (no case-insensitive collisions with `sources`). There are no exclusions, so the backlog is entirely a budget question. |
| Concurrency / memory / rate | Single process, sequential HTTP, per-provider spacing, 8 MiB response cap read into memory per request. The memory cap is comfortable at 192 MB; bandwidth and politeness are the real limits. |
| Retry / failure | `dead`/`error` back off 7→14→28→56 days, keyed on **total** `probe_count`, not consecutive failures. `active_non_uk`/`empty` back off 30 days (60 after 2 probes). **Any 429**, including one from an employer's own website during identity verification, aborts the entire run with no `Retry-After` handling. The board being probed when a 429 hits is not recorded. |
| Empty / dead / non-UK | Correctly separated (`empty` 156, `dead` 16 = 404s, `active_non_uk` 1,035). **Defect:** the Lever probe fetches one page (`limit=100`) and computes `truncated_lever_page` but never persists it. For boards at exactly 100 (kpler, weloglobal, woven-by-toyota) the stored UK/total counts are cap artefacts. |

**Prioritisation gap:** the priority score uses `uk_hint` (name regex), `.uk` domain, verified identity and prior yield. None of these exist for unprobed boards, so exploration order is a hash. Missing signals:
- watchlist and registered-employer matches;
- agent-evidence mentions (only used for already-referenced keys);
- directory metadata such as country.

## 5. Workstream 2 — Activation: gaps

1. **Identity gate yield is 0% for Lever, about 0% for Greenhouse, about 48% for Ashby.** Ashby's API returns `companyWebsite`; GH and Lever require scraping the hosted page. Lever pages are JS-rendered, and on Greenhouse the "first external link" heuristic picks wrong targets (e.g. `inc.com/best-workplaces`, a PDF on `files.bakerhicks.com`).
2. **No retry or escalation.** `hosted_link_only` and `unverified_js_or_blocked` are terminal. There is no next-retry time, no attempt history and no owner escalation queue.
3. **Owner-anchored identity is unused.** For watchlist employers the owner has already recorded the official careers URL. Bloxd, 51D and Resonance's `careers_url` *is* their Ashby board, and Healf's official careers page embeds `jobs.ashbyhq.com/healf/embed`. That is stronger evidence than the backlink heuristic, yet none of these are sources.
4. **Employer linking by slugified `company_hint`** attaches to any existing employer with the same slug. Name equality is treated as identity. Existing employer rows also keep `watch_status='unverified'` after activation, because only newly created rows get `listed_in_feed`.
5. **Latent deadlock.** `stage_auto_candidates` counts every `candidate` with the `auto_activation:` prefix against `max_activations_per_run`, including ones whose validation **failed**. Validation never retires them. Three permanently failing candidates (e.g. any Lever board with ≥100 postings, which by definition is never `absence_safe`) would stop all staging indefinitely.
6. **Not auditable for "why not".** Deferral reasons are computed and then reduced to `deferred_count` by `run_operation.py`. Activations are auditable (actor plus `mapping_evidence`); rejections are not persisted anywhere.
7. **Deactivation safeguards are unscheduled.** Reversibility exists in code but nothing runs it.
8. **`absence_safe` assumes a single response.** Multi-page feeds (Lever >100, every Workday site) can never satisfy the current definition, so they can never auto-activate. They would also land in finding 5.

## 6. Gaps preventing Lloyds (and other Workday employers)

Evidence: `lloydsbankinggroup.com/careers.html` links to `lbg.wd3.myworkdayjobs.com/LBG_Careers`. `robots.txt` allows 8 site paths: LBG_Careers (109 jobs), Graduate_careers (16), Undergraduate_careers (29), LBG_HigherApprenticeCareers, Lloyds_Technology_Centre, broadbean_external, LBG_Singapore and USA_Careers. Job pages expose `JobPosting` JSON-LD. The listing API (`/wday/cxs/lbg/{site}/jobs`) returns `total` and 20 rows per page.

| Layer | Gap |
|---|---|
| Schema | `workday` is rejected by CHECK constraints on `sources`, `discovered_boards` and `discovery_candidates`. One migration is needed. |
| Source identity | A Workday source is *(tenant host, `wdN` instance, site)*, and one employer has several. Encodable within the existing `BOARD` regex as `lbg.wd3.Graduate_careers` (no new column), but the canonical case and namespace uniqueness need defining. |
| Transport | `feeds.request_json` is GET-JSON-only and rejects redirects. Workday needs sitemap XML plus HTML JSON-LD extraction (or POST JSON for the listing API). |
| Adapter | `feeds.collect_board`, `collection.fetch_records`, `replay_native` and `_link` URL validation are all per-provider and have no Workday branch. |
| Completeness | No single-response feed exists. `absence_safe` needs a provider-specific definition (e.g. sitemap fetched completely, every URL parsed, count equals the listing `total`). Until then Workday must run **positive-only** (no `not_seen` inference). |
| Request cost | Descriptions are per job: Lloyds' UK sites mean about 160 job-page fetches (~26 KB each, ~4 MB) per full refresh. The current collector refetches everything every run. That is acceptable for one tenant, but many tenants need a change-detected refresh. |
| Discovery | No directory of Workday tenants exists. Tenants must be found from official careers pages (watchlist first). This also gives strong identity evidence for free: the official site links to the tenant. |
| Dates / deadlines | `postedOn` is relative text ("Posted 2 Days Ago"), so it must not be converted. JSON-LD `datePosted`/`validThrough` and API `startDate`/`endDate` are structured. `validThrough`/`endDate` should be stored as a structured, attributed claim and must not be relabelled as an application deadline. |
| Duplicates | The same requisition can appear on several sites, giving different posting keys. That needs opportunity-level linking (`identity.py`), not ingestion-time merging. |
| Policy | `feeds.py` states "documented public ATS posting APIs". The `cxs` listing endpoint is undocumented, while the sitemap and schema.org JSON-LD are published standards. This needs an owner decision (below). |

Other watchlist employers by platform (static careers-page fingerprint):
- **SAP SuccessFactors:** BBC, BT, JLR. By count, this is the next most valuable adapter for the current watchlist.
- **iCIMS:** ARM.
- **Avature:** Bloomberg.
- **Not determinable statically (JS-rendered or 403):** Revolut, HRT, BAE, MathWorks, Wise, Starling, Quantexa, Redgate, G-Research and others.

## 7. Reuse rather than rebuild

- **The probe queue:** `discovered_boards` plus the prioritised SQL selector is already durable, bounded and lock-safe. Improve the signals; don't add a queue system.
- **The three-phase least-privilege activation chain,** `check_endpoint`, `activate_source` and the guarded `sources` CHECK (monitored requires mapping evidence): Workday plugs into this unchanged once `fetch_records` supports it.
- **Candidate evidence** (0011 snapshots) and `filtering.screen()`: unchanged, preserving suitability separation.
- **Deactivate/reactivate:** just schedule it.
- **Investigation flags (0013):** the natural hook for watchlist-driven priority.

## 8. Proposed implementation sequence

| # | Milestone | Depends on | Migration | Main risks |
|---|---|---|---|---|
| M0 | **Funnel hardening:**<br>• failed staged candidates no longer block the cap (count only pending/validated; mark failed with reason)<br>• per-host 429 handling (identity-site 429 skips identity, not the run; honour `Retry-After`; record the board)<br>• allowlisted deferral-reason counts in run logs<br>• scheduled deactivation **report** (dry-run)<br>• persist Lever truncation | — | No | Low. Pure behaviour fixes with failure-path tests. |
| M1 | **Workday for owner-registered sites:**<br>• `workday` provider<br>• sitemap + JSON-LD adapter<br>• positive-only collection<br>• owner registers Lloyds' UK sites via the existing source workflow (identity anchored on lloydsbankinggroup.com → tenant link) | M0 (cap fix) | **Yes** (provider CHECKs) | Adapter fidelity, request cost, cross-site duplicates, page-format drift. Qualify against live Lloyds before activation. |
| M2 | **Verification attempts:**<br>• attempt table: board identity, evidence, failure reason, next retry, final status<br>• bounded retries/backoff<br>• owner-anchored identity (watchlist careers URL → board) as a verification method<br>• `escalated` state for ambiguity<br>• employer linking by verified identity, not slug | M0 | Yes | Defining "sufficiently verified" for each method; ensuring a failed lookup never implies no vacancies. |
| M3 | **Probe queue signals and throughput:**<br>• watchlist/registered-employer matches and agent mentions as priority inputs<br>• Lever pagination in probes<br>• budget retune (bytes cap first)<br>• observability: CloudWatch metrics and an alarm on repeated 429 / zero throughput | M2 for identity-aware priority | Possibly none | Politeness and upstream rate limits; keep exploration share to avoid starvation. |
| M4 | **Workday discovery and absence-safety:**<br>• tenant detection from official careers pages<br>• qualified `absence_safe` definition<br>• auto-activation eligibility for Workday<br>• fleet-cap review | M1, M2 | Small | Tenant ambiguity (shared tenants, agencies like `broadbean_external`). |
| M5 | **Next adapters:** SuccessFactors (BBC, BT, JLR), then iCIMS/Avature, by measured watchlist value | M1 pattern | Per provider | Heterogeneous, less standardised feeds. |

Cross-cutting: integration tests on disposable PostgreSQL 17 (`scripts/test_postgres.sh`), failure-path tests for every new halt, retry or ambiguity path, and the established backup → artifact → guarded release procedure for every deploy.

## 9. Recommended first milestone

**M0 + M1 as one release train, delivered as two reviewable changes:**
- **M0 first.** It is small, has no migration, and removes the deadlock that M1/M4 multi-page sources would otherwise hit.
- **Then M1, scoped to Lloyds' UK-facing Workday sites,** registered and verified through the existing owner source workflow. Collection is positive-only, and auto-activation of Workday stays off.

**Why this first:**
- It closes the single largest named gap (16 graduate schemes and 29 internships invisible today).
- It exercises the provider-extension path end to end on one well-understood tenant.
- It reuses the activation, validation, collection and evidence layers unchanged.
- It leaves the discovery and activation policy changes (M2–M4) to be made with evidence from a working adapter.

**Exit criteria for M1:**
- Lloyds sites validated with `evidence_kind='live'`.
- Postings published with JSON-LD provenance; `validThrough` stored as an attributed structured claim.
- Request and byte cost per run measured.
- No change to existing sources' collection results.
- MCP search returns the Lloyds graduate schemes.

### Decisions needed from the owner

1. **Workday access method:** sitemap + JSON-LD (published standards, robots-advertised; *recommended*) versus the undocumented `cxs` JSON listing API (cheaper paging, a `total` count), or sitemap primary with `cxs` `total` only as a completeness cross-check.
2. **Lloyds site scope:** recommend LBG_Careers, Graduate_careers, Undergraduate_careers, LBG_HigherApprenticeCareers; verify Lloyds_Technology_Centre's location before including it; exclude LBG_Singapore, USA_Careers and broadbean_external. This is source scoping, not suitability; screening still runs on everything collected.
3. **Fleet caps** (60 boards / 6,000 postings): keep for M0–M1; revisit with measured storage growth before M3/M4.
4. **Approval to implement M0 and M1** (code, tests and migration on a branch; no deploy without a separate instruction).

---

## 10. Owner decisions (29 November 2026) and evidence gathered during implementation

1. **Workday access:** sitemap discovery plus schema.org `JobPosting` only. No undocumented APIs.
2. **Lloyds scope:**
   - Included: LBG_Careers, Graduate_careers, Undergraduate_careers, LBG_HigherApprenticeCareers.
   - **Lloyds_Technology_Centre investigated and excluded:** all 43 sitemap URLs are located at
     Hyderabad Knowledge Park (India).
   - Excluded by decision: Singapore, USA and broadbean_external.
3. **Fleet caps** stay at 60 boards / 6,000 postings. Cap utilisation, per-run resource usage
   (child CPU, peak RSS) and every rejected activation (reason codes) are now instrumented.
4. **M0 + M1** implemented on branch `feat/discovery-m0-m1-workday`; not deployed. See
   `docs/DISCOVERY_M0_M1_IMPLEMENTATION_REPORT.md`.

**New evidence:** Workday sitemaps stop at 100 URLs. LBG_Careers lists 100 URLs while the site
reports 109 jobs, and NVIDIA lists 100 against 2,000. Enumeration completeness therefore has to be
recorded per run and cannot be assumed. Lloyds' graduate, undergraduate and apprentice sites are all
below the cap.

**Priorities after M0 + M1 (owner order):**
1. Retryable identity verification for the 43 blocked UK-relevant boards.
2. Watchlist-anchored identity verification from official careers pages.
3. Targeted probing of the nine plausible unprobed watchlist boards.
4. Better general queue ordering.
5. Broader Workday discovery.
6. SuccessFactors and further ATS integrations.
