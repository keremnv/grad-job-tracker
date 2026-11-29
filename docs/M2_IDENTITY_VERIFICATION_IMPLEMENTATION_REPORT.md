# M2 — Identity verification: implementation and shadow-run report

**Branch:** `feat/m2-identity-verification` (local, not pushed). **Not deployed.**
**Date:** 29 November 2026.
**Design:** `M2_IDENTITY_VERIFICATION_DESIGN.md`, approved with the owner decisions in §1.

## 1. Owner decisions → implementation

| Decision | Implementation |
|---|---|
| 1. Watchlist-anchored auto-activation; a recorded ATS URL may not authenticate itself | **Method `owner_anchor`** (tier `owner_anchor`, auto-eligible): the owner-recorded `careers_url` page, or a same-site careers page at most two levels down, must reference the exact board. If the recorded URL **is** an ATS board, the attempt records `owner_url_is_board_needs_independent_provenance` and makes no request. Only independent two-way evidence can then verify the board. After that, the owner's record identifies *which* employer it is (51D, Bloxd) |
| 2. Greenhouse redirect plus reciprocal link; keep the full chain | **Method `ats_declared_crawl`** fetches the Greenhouse hosted board **without following redirects**, records each hop (`url`, `http_status`, `location`) in `identity_attempts.redirect_chain`, and crawls the target's registrable domain for a backlink. A redirect alone stays `ats_declared` (one-directional) |
| 3. Reviewable owner confirmation, Actions-MCP-compatible, exception only | Append-only `identity_reviews` and `identity_review_decisions` (owner-audited).<br>• **Opened automatically** only for `ambiguous` results, or after retries on an ATS-declared website are exhausted.<br>• **Recipe `decide_board_identity`** in `owner_workflows.sql`: flat SQL, `expected_attempt_id` stale-state guard, read-back check. It is parsed by the same `owner_tools.statements()` the Actions MCP uses.<br>• **Not exposed as an MCP tool:** `REVIEW_ONLY` is excluded from `RECIPES`, so exposure needs its own approval.<br>• **Effect of a decision:** a confirmation only satisfies the identity gate (caps and validation still apply); a rejection blocks even strong automatic evidence |
| 4. Initial limits plus instrumentation | 4 pages, depth 2, and 24 MiB / 200 requests / 40 attempts per daily run; re-verification after 90 days. `run_operation identity-verify` logs allowlisted `outcomes`, `reasons`, `tiers`, `methods`, `scan_outcomes`, `budget_exhausted`, `queue` / `queue_remaining`, `cooldowns_set` and `rate_limit_events`, with child CPU and peak RSS |
| 5. Employer-first discovery into the same registry | **`watchlist_scan`** scans each watchlist employer without a source. Every exact Greenhouse, Ashby or Lever board it finds is upserted into `discovered_boards` with `directory_sources ∋ watchlist:<slug>`, provenance (page URL and scan attempt ID), and a targeted-probe flag. Those boards then go through the same probing, deduplication (`board_key`), verification and gates. Name-matched unprobed watchlist boards are flagged for targeted probing (`identity:watchlist_hint`). A name match is a reason to look, never identity evidence |

## 2. What was built

| Area | Files |
|---|---|
| Migration 0016 | `src/jobwatch/postgres/migrations/0016_identity_verification.sql` (details below) |
| Verifier (pure, injectable transport) | `src/jobwatch/discovery/identity.py` (details below) |
| Cycle (collector role) | `src/jobwatch/postgres/identity_verification.py`: queue (watchlist-anchored → UK-relevant yield → due retries → re-verification), retry state machine, domain-based `resolve_employer`, watchlist discovery, **shadow mode** (a `READ ONLY` session with no transaction held open during network I/O), CLI |
| Activation gates | `auto_activation.py`: `effective_identity` / `identity_gate_reasons`; specific deferral codes (`identity_weak_ats_declared`, `identity_escalated`, `identity_exhausted`, `identity_retry_pending`, `identity_review_open`, `identity_owner_rejected`). `stage_employer` resolves employers by domain and defers on `employer_slug_collision` or `employer_domain_ambiguous`. Activation sets an existing employer's `watch_status` from `unverified` to `listed_in_feed` |
| Scheduling | New `jobwatch-identity-verify.{service,timer}` (collector, 04:20 UTC, before staging at 04:50). The probe run's inline identity check is disabled (`--verify-limit 0`); the legacy writer now also sets `identity_tier` |
| Owner workflow | `sql/postgresql/owner_workflows.sql`: `decide_board_identity`; `owner_tools.REVIEW_ONLY` |
| Read access | Research and agent roles already see the derived state through `research_discovered_boards`. Optional, separately approved grants for history are in `sql/postgresql/identity_verification_access.sql` (never run automatically) |
| Backup and import fidelity | The new tables are added to the backup fingerprint (`database_backup.py`) and to the importer's schema check |

**Migration 0016:**
- **New tables:** `identity_attempts` (append-only, one row per attempt or scan), `identity_host_cooldowns`, `identity_reviews` and `identity_review_decisions`. Triggers block UPDATE and DELETE on all three history tables, even for the schema owner, and privileges grant only SELECT and INSERT.
- **Views:** `board_identity_reviews` and `research_identity_attempts`; `research_discovered_boards` is extended.
- **Derived state on `discovered_boards`:** `identity_tier`, attempt count, failure streak, next attempt, reason, verifier version, last attempt, domain and `employer_id`. Existing evidence is backfilled (`verified_official_link` → `bidirectional`, `hosted_link_only` → `ats_declared`).

**Verifier (`identity.py`):**
- **Fetching:** budgeted, cooldown-aware, per-host-polite. Redirects are followed manually with each hop recorded, and only to public `https` targets.
- **Bounded crawl:** breadth-first over same-registrable-domain careers links.
- **Exact board-reference extraction:** no substring matches; Workday references are recorded as unsupported.
- **Ranked website candidates:** a third-party denylist matched by domain rather than substring, asset and file-host rejection, and a name-consistency check.
- **Three methods:** `verify_owner_anchor`, `verify_ats_declared` and `scan_employer`.

### Fixes for the observed failures

| Observed failure | Fix | Regression test |
|---|---|---|
| Lever: `main-header-logo` lies beyond the 512 KB cap (CSS before the header is about 780 KB) | Stream the hosted page, stop at the header (1.5 MiB hard cap), parse the logo tag directly; fall back to name-consistent page links (one extra fetch) when the logo points back to Lever | `test_header_logo_beyond_legacy_512kb_cap_is_found` (asserts the legacy extractor fails on the same page), `test_self_logo_falls_back_…` |
| `http://`-only official sites | Upgrade once to `https`; never fetch plain HTTP | same, `assertNotIn("http://…", web.calls)` |
| Greenhouse 302 to the employer careers page was discarded | Redirect captured as `ats_redirect` with the full chain | `test_hosted_board_redirect_is_kept_and_corroborated`, `test_redirect_without_backlink_stays_one_directional` |
| Greenhouse "first external link" (inc.com, a PDF, a search URL) | Ranked candidates, denylist, asset rejection, name preference | `test_wrong_first_links_are_rejected_and_named_domain_preferred` |
| Ashby careers page deeper than `/careers` | Depth-2 crawl | `test_careers_page_at_depth_two_verifies`, `test_legacy_checker_missed_the_same_site` |
| Official page **redirects** to the board (Wayve `/careers/join-us/` → `jobs.ashbyhq.com/wayve`; found in shadow) | An official-domain URL redirecting to the **exact** board counts as a backlink (`via: official_redirect`); a redirect to another board does not | `test_official_page_redirecting_to_the_exact_board_corroborates`, `…_different_board_does_not_corroborate` |
| `"x.com" in host` substring matching (would match `netflix.com`) | Domain-suffix matching | `test_third_party_matching_is_by_domain_not_substring` |

## 3. Guarantees (owner requirements) and where they are enforced

- **Weak or ambiguous evidence cannot auto-activate.**
  - `effective_identity` accepts only the `bidirectional` or `owner_anchor` tiers with a verified status, or an owner `confirm`. An open review, escalation, `ats_declared` or `exhausted` defers.
  - A backlink from a name-inconsistent domain → `ambiguous`.
  - Two employers' pages claiming one board → `ambiguous`.
  - Slug collision with a different or unknown domain → `ambiguous`.
  - Tests: `GateTests`, `test_backlink_from_mismatched_domain_never_activates`, `test_two_employers_claiming_one_board_…`.
- **A failed verification is not vacancy closure.** The cycle never writes `sources`, postings, screening or `missing_since`. Test: `test_shadow_mode_writes_nothing_and_failures_leave_sources_alone` (the sources table is byte-identical, and nothing is paused).
- **Reproducible and auditable.** Every attempt row carries `verifier_version`, anchor, redirect chain, the pages fetched (URL, final URL, status, bytes, truncation, depth), exact evidence (`board_ref`, `page_url`, `via`), conflicts, cost, timestamps and actor. Owner decisions are additionally captured in `owner_audit`.
- **Conflicting evidence is retained.**
  - History is append-only (trigger plus privileges). Test: `test_history_is_append_only`.
  - A verified board is never automatically downgraded; a later failure or conflict is recorded, flagged in `identity_reason`, and opens a review if it is ambiguous.
  - An ambiguous attempt keeps its backlink evidence alongside the conflict.
- **Existing sources and owner permissions are intact.**
  - No changes to `sources` grants. The collector gains INSERT on the history tables and nothing on owner tables.
  - The owner can only INSERT decisions.
  - Existing registrations (including the four Lloyds sources) are never touched by the verifier.
- **Resource consumption is bounded.**
  - Per run: requests, bytes, attempts and scans. Per site: 4 pages, depth 2, at most 1.5 MiB per page. Per host: 0.5 s pause, with persistent 429 cooldowns honouring `Retry-After`.
  - When the budget runs out, the in-flight attempt is abandoned rather than recorded (the board stays due), and `budget_exhausted` is logged.
  - Tests: `test_budget_exhaustion_…`, `test_429_persists_a_host_cooldown_across_runs`, `test_no_transaction_is_held_open_during_network_io`.
- **Deactivation stays dry-run only.** Unchanged. The M0 report timer and the `deactivate --apply` owner-only phase are untouched.
- **Suitability stays separate.** Identity uses only employer-to-board provenance. It reads no vacancy text, screening verdicts or personal data, and never feeds screening.

## 4. Tests

| Suite | Result |
|---|---|
| Offline (`tests/`) | **410 passed.** 34 are new in `test_identity_verification.py`: Lever, Greenhouse and Ashby regressions, owner anchor, watchlist scan, bounds, retry scheduling, employer resolution, gates and operations |
| Disposable PostgreSQL 17 (`scripts/test_postgres.sh`) | **245 passed, 2 skipped** (the usual skips). 13 are new in `test_identity_verification_pg.py`: watchlist-only discovery, recorded-ATS-URL provenance, ambiguity → review → owner recipe (including a stale-attempt refusal), mismatched-domain backlink, domain resolution and slug conflict, staging reuse, persisted retry schedule, persistent cooldown, append-only history, shadow writes nothing, no transaction held during I/O, budget exhaustion, and watchlist hint flagging |

Existing tests updated: schema view and table pins, importer and backup table sets, and the release whitelist.

## 5. Shadow run against production (read-only)

The branch's two new modules were overlaid on the deployed `a38b15e` package in a temporary directory on the host. They ran as `jobwatch-collector` with `--dry-run`. In this mode every statement runs in a READ ONLY transaction, and against the pre-0016 schema the cycle refuses non-dry runs outright. A deliberately **unbounded** budget (900 requests, 96 MiB) was used so the whole backlog was evaluated once. The temporary files were removed afterwards.

Three runs were made: an initial run, a re-run after the official-redirect fix, and a confirmation run after the session fix. The figures below come from the second run, unless marked "third run".

### Coverage

**43 identity-blocked UK-relevant boards plus `fluidstack` (not checked) and `quantexa` (45 boards, 161 UK-relevant vacancies):**

| Provider | Boards | Verified (bidirectional) | Unresolved |
|---|---|---|---|
| Lever | 16 | **7**: `kpler`, `larian`, `valarian`, `investorflow`, `objective`, `terrific-innovation`, `weloglobal` | JS careers page 6, no declared website 2, blocked 1 (`wisdomtree-2`) |
| Ashby | 12 | **1** (`wayve`, via the official redirect) | JS-rendered careers page 7, blocked 2 (`loveholidays`, `persona`: HTTP 403), 429 1 (`fluidstack`; cooldown set), ambiguous 1 (`3e` → `3eco.com`; the backlink exists but the name check is inconclusive) |
| Greenhouse | 17 | **1** (`blenheimchalcot`, at `/graduate-programme`) | No employer website on the hosted page and no redirect: 8 (`cfoinsights`, `toggleai`, `bakerhicks`, `dwelly`, `pdtpartners`, `recycleye`, `alphafmc`, `gravitonresearchcapital`). Redirect or website without a backlink: 8 (e.g. `squarepointcapital`, `stepstone`, `slice`, `rubrik`, `platformsh`) |

- **Overall:** **9 of 45 boards (20%) newly verified**, carrying **24 of 161 UK-relevant vacancies (15%)**. The legacy checker verified 0 of these.
- **Third run:** it also verified `ashby:harmonic-security-inc`, which the scheduled 19:30 probe had just added to the blocked set.
- **Activation:**
  - `kpler` and `weloglobal` report exactly 100 vacancies, the Lever single-page cap, so validation can never be `absence_safe`. They would stage and then fail validation until Lever pagination lands (M3).
  - **Realistic near-term activations: 7 boards, 17 UK-relevant vacancies, about 275 listed postings.** Wayve's 150 is the largest.
  - With 41 of 60 boards monitored and 3 activations per run, this takes about 3 days of the normal pass.

**Watchlist backlog:**

- **Scans:** 25 watchlist employers have no source.
  - 17 careers pages contain no static board reference: other ATS platforms (Avature, SuccessFactors, Workday) or JS-rendered pages. This includes Quantexa and Wise.
  - 2 are blocked (HTTP 403: Hudson River Trading, Revolut) and 2 were unreachable (DV Trading, JLR).
- **Boards found:** 4 watchlist boards, 2 of them new to the registry:
  - `ashby:healf`: **verified (owner anchor)**, from the official page's embed.
  - `ashby:bloxd`: **verified (bidirectional)**. The Ashby-declared website `bloxd.company` links back; it is linked to the Bloxd employer through the owner's record.
  - `ashby:51d` (new): **verified (bidirectional)** through `51d.co/people/careers/`.
  - `ashby:resonance` (new): **escalated**. The Ashby-declared website is `gutenberg-holding.com`, which doesn't match "Resonance (Applied AI)". This is exactly the self-authentication risk decision 1 guards against.
- **Hint flags:** 8 name-matched unprobed watchlist boards would be flagged for targeted probing: `ashby:red-gate`, `ashby:relay`, `lever:relay`, `greenhouse:dvtrading`, `greenhouse:wehrtyou`, `greenhouse:wise`, `ashby:bloxd`, `ashby:healf`. These boards are **unprobed**, so whether they have UK vacancies is still unknown. Identity is not vacancy evidence.

**Owner reviews:** 2 would open in the first run (`resonance`, `3e`). Other boards are reviewed only after their retries run out.

### Resource consumption

| Measure | Value |
|---|---|
| Requests / bytes | 213 / 53.5 MiB (third run: 215 / 54.2 MiB) |
| Wall time | 127–137 s |
| CPU | 21.8 s |
| Peak RSS | 80 MB, under the unit's 192 MB `MemoryMax` |
| 429s | 1 (fluidstack) |

- **Cost per board** is about 1.2 MiB. The heaviest are Lever pages that need the full-page fallback (about 1.5 MiB each), plus large marketing pages (`quantexa` 4.3 MiB, `wintermute` 4.1 MiB).
- **At the approved 24 MiB per day,** the initial backlog clears in **about 3 daily runs**. After that, load is small: retries are 14 days or more apart and re-verification is every 90 days. `budget_exhausted` and `queue_remaining` in the run log will show whether 24 MiB fits.
- **The shadow run found and fixed a real defect.** It first held one READ ONLY transaction across minutes of network I/O, and the collector's idle-in-transaction timeout ended the connection; the results had already been computed. Shadow now uses a read-only session and never holds a transaction open (PG test added). The confirmation run was clean.

## 6. Remaining architectural limitations

1. **JS-rendered careers pages** (about 21 of the unresolved boards): no static backlink exists, and headless rendering is out of policy. These boards retry at 14, 30 and 60 days, then escalate to owner review. Manual confirmation therefore remains the only path for a large share of the boards.
2. **Greenhouse boards that declare no website or redirect** (8): no automatic identity path unless a watchlist anchor exists. Greenhouse's documented boards API returns the company `name` only, with empty `content` in the samples.
3. **Name consistency is conservative** for short or abbreviated names (`3e`/`3eco.com`) and rebrands (`platformsh`/`upsun`). These escalate instead of verifying, by design.
4. **Lever 100-posting cap:** verified Lever boards at 100 vacancies can't pass `absence_safe` validation (M3: Lever pagination).
5. **Registrable domains** use a built-in suffix list rather than the Public Suffix List. Unusual suffixes may be misgrouped; the effect is a missed corroboration or an escalation, never a false link, because exact board references are required.
6. **Watchlist discovery covers Greenhouse, Ashby and Lever only.** Workday references are recorded as `unsupported_refs`; registering them remains the owner workflow. Other platforms wait for M5 adapters.
7. **Employers that already have a source are not re-scanned** for additional boards. That would be a cheap follow-up.
8. **The retry state machine has not run in production.** The shadow ran against the pre-0016 schema, where every board is treated as fresh. Retry, cooldown and review behaviour is covered by the disposable-PG tests only.

## 7. Deployment sequence (when approved; not executed)

1. Backup. Pause the writer timers, now including `jobwatch-identity-verify.timer`.
2. Install the release, apply **0016**, and verify:
   - tables, triggers and grants;
   - the backfill counts: `bidirectional` equals the old `verified_official_link` count, `ats_declared` equals `hosted_link_only`;
   - no changes to `sources` or postings.
3. Optional, separately approved: `identity_verification_access.sql` for read-only agent visibility of the history.
4. Run `python -m jobwatch.postgres.identity_verification --dry-run --details` as collector, then enable `jobwatch-identity-verify.timer`.
5. Restore the timers. After the next 04:20 and 04:50 runs:
   - check `identity_attempts`, `identity_reviews` and `deferral_reasons`;
   - confirm the backup fingerprint includes the new tables.

**Rollback:**
- Disable `jobwatch-identity-verify.timer` and switch `current` back to `a38b15e`.
- The previous code ignores the new columns and tables, and its importer and backup table checks would need the 0016 table names.
- Data written by the verifier is append-only history and derived state, and can be left in place.
