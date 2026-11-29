# M2 — Retryable, official-careers-page-anchored identity verification (proposed design)

**Status:** approved by the owner with decisions (29 Nov 2026) and implemented on branch `feat/m2-identity-verification`, **not deployed**. See `M2_IDENTITY_VERIFICATION_IMPLEMENTATION_REPORT.md` for what was built, deviations from this proposal, and shadow-run results.
**Inputs:**

- Read-only production SQL at 17:50 UTC.
- The audit (`DISCOVERY_COVERAGE_AUDIT_20261129.md`, §5 and §10).
- About 25 polite public GETs to reproduce the Greenhouse and Lever failures.

## 1. What is blocked today (production, 29 Nov 2026)

There are 45 `active_uk_relevant` discovered boards without a source:

| Provider | Identity status | Boards | Website known | Root cause (reproduced) |
|---|---|---|---|---|
| Ashby | `verified_official_link` | 2 (`fleetcraft`, `maki`) | 2 | Not blocked: eligible, will be staged at 04:50 UTC |
| Ashby | `hosted_link_only` | 11 | 11 | Website known from Ashby's `companyWebsite`; only the homepage and `/careers` are checked, and the careers page is deeper or JS-rendered |
| Ashby | `not_checked` | 1 (`fluidstack`) | 0 | Never reached; there is a 15-per-run limit and no retry |
| Greenhouse | `hosted_link_only` | 9 | 9 (mostly wrong) | The "first external anchor" heuristic picks wrong targets: `inc.com/best-workplaces/2023`, a BakerHicks PDF, a Rubrik search URL, a Jensen Hughes "about" page, a third-party `firststage.co` page |
| Greenhouse | `unverified_js_or_blocked` | 8 | 0 | `job-boards.greenhouse.io/<board>` **302-redirects to the employer-configured careers page** (e.g. squarepointcapital → `squarepoint-capital.com/open-opportunities`; stepstone → `stepstonegroup.com/current-opportunities/`). urllib follows it silently, and the redirect, which is the evidence, is discarded |
| Lever | `unverified_js_or_blocked` | 16 | 0 | **Byte cap.** Lever hosted pages are about 720–810 KB with inline CSS in `<head>`. The `main-header-logo` anchor carrying the employer website (`kpler.com`, `wintermute.com`) lies **beyond the 512 KB read limit**. The extractor finds it in the full page and nothing in the truncated one. Separately, `public_url` rejects `http://` sites (`apolloresearch.ai`) |

**Identity is checked once and never retried.** The 43 non-eligible boards are therefore permanently stuck,
whatever happens on the employer's site.

**Sampled bidirectional corroboration** (official site → careers links, depth ≤ 2, ≤ 3 pages):

| Board | Result |
|---|---|
| `ashby:wayve` | ✅ `wayve.ai/careers/join-us/` references `ashbyhq.com/wayve` |
| `lever:kpler` | ✅ `kpler.com/company/careers` references `lever.co/kpler` |
| `ashby:encord`, `ashby:modal`, `lever:wintermute-trading` | ❌ careers pages are client-rendered |
| `ashby:quantexa` | ❌ the first 3 career links don't reference the board |
| `ashby:loveholidays` | ❌ HTTP 403 on the homepage |

The improved method should verify a substantial minority of the 45, not all of them. The remainder needs an owner-review path rather than heuristics that loosen the standard.

### Watchlist boards

The audit's "nine", re-derived: 25 watchlist employers have no source. The directory matches are below.

| Employer | Matching board(s) | State | Notes |
|---|---|---|---|
| Bloxd | `ashby:bloxd` | Unprobed | Owner `careers_url` **is** `jobs.ashbyhq.com/bloxd` |
| DV Trading | `greenhouse:dvtrading` | Unprobed | |
| Healf | `ashby:healf` | Unprobed | The owner careers page embeds `jobs.ashbyhq.com/healf/embed` (audit) |
| Hudson River Trading | `greenhouse:wehrtyou` | Unprobed | `ashby:hrt` was probed as `empty` |
| Redgate | `ashby:red-gate` | Unprobed | |
| Relay Technologies | `ashby:relay`, `lever:relay` | Unprobed | Generic slug, so ambiguity is likely |
| Wise | `greenhouse:wise` | Unprobed | Owner careers URL is `wise.jobs` |
| Quantexa | `ashby:quantexa` | Probed, `hosted_link_only` | One of the 45 above |

That is 8 unprobed boards across 7 employers, plus Quantexa among the blocked boards. In addition:

- **Fifty One Degrees and Resonance:** the owner's careers URL is itself an Ashby board, `jobs.ashbyhq.com/51d` and `jobs.ashbyhq.com/Resonance`. **Neither is in the directory at all**, so no board row exists.
- **Matches by slug or name are only candidate-generation hints.** Generic slugs such as `relay` must not be trusted.

## 2. Principles carried forward

- **Identity failure only blocks activation.** It never implies "no vacancies", and never pauses or alters an existing source.
- **No circumvention.** No headless rendering, no WAF or challenge bypass, no guessed domains. Only public static HTML and documented ATS endpoints.
- **Every decision is an inspectable, dated attempt** with exact evidence (the matched needle and page URL), not a score.
- **Evidence tiers are explicit.** Automatic activation consumes only bidirectional or owner-anchored evidence. One-directional ATS claims go to owner review.

## 3. Architecture

### 3.1 Data model (migration 0016)

`jobwatch.identity_attempts` is append-only and holds one row per attempt.

| Column | Meaning |
|---|---|
| `id`, `board_key` (FK), `verifier_version` | Attempt identity and code version |
| `method` | `owner_anchor` · `ats_declared_crawl` · `hosted_link` (legacy) |
| `anchor_url`, `anchor_kind` | Where the attempt started: `owner_recorded` (employers.careers_url), `ats_redirect`, `ats_header_link`, `ats_api_website` |
| `pages` jsonb | `[{url, final_url, http_status, bytes, truncated}]`, official-site pages only, capped |
| `outcome` | `verified` · `not_corroborated` · `ambiguous` · `blocked` (403, challenge) · `rate_limited` · `transient_error` |
| `reason_code` | Allowlisted internal code, e.g. `careers_js_rendered`, `third_party_link`, `domain_name_mismatch`, `multiple_employers` |
| `evidence` | The exact needle and the URL it was found at, or `NULL` |
| `requests`, `bytes`, `started_at`, `finished_at` | Cost and timing |

New columns on `discovered_boards`. They form a derived current state; the attempts table is the history.

- `identity_tier`: `bidirectional` · `owner_anchor` · `owner_confirmed` · `ats_declared` · `none`.
- `identity_attempts`, `identity_next_attempt_at`, `identity_reason`.
- `employer_id`: set only from verified identity (§3.5).
- The `identity_status` vocabulary is widened with `verified_owner_anchor`, `escalated` (needs owner review) and `exhausted`. Existing values keep their meaning.

The `research_discovered_boards` view and the MCP schema expose all of the above. They are read-only for agents.

### 3.2 Verification methods (strongest first; the first success wins)

**A. `owner_anchor`** (tier `owner_anchor`, auto-eligible). The start point is an owner-recorded `employers.careers_url`.

1. If the URL **is** the hosted board (`jobs.ashbyhq.com/bloxd`), the board is verified immediately.
2. Otherwise fetch the page, follow at most one redirect within the same registrable domain, and look for the exact board needle. That includes embeds such as `ashbyhq.com/healf/embed`, `greenhouse.io/embed/job_board?for=wise`, and `lever.co/<board>`.
3. If the page links to other same-site careers pages, crawl those as in method B.

This method also feeds **discovery**: ATS references found on a watchlist page create or flag `discovered_boards` rows with `directory_sources ∋ 'watchlist'`. This is the second entry path the audit found missing, and it covers 51D and Resonance.

**B. `ats_declared_crawl`** (tier `bidirectional`, auto-eligible). The ATS supplies the website and the official site must link back.

- **Website, by provider:**
  - Ashby: the API's `companyWebsite`.
  - Lever: the `main-header-logo` href, read with a header-scoped stream (below).
  - Greenhouse: the `Location` of the hosted board's 302, recorded as anchor `ats_redirect`. Otherwise use ranked anchors (below).
- **Bounded same-site crawl:**
  - Start from the homepage and the declared careers URL.
  - Follow up to **4 pages, depth ≤ 2**, on the same registrable domain.
  - Follow only links whose path or text matches `career|jobs|join|vacanc|opportunit|open-roles|work-with`.
  - Look for the exact board needles (unchanged from today).

**C. Escalation (tier `ats_declared`, never auto).** If the ATS declares a plausible website but nothing on it corroborates the board, because the page is JS-rendered or blocked, the board becomes `escalated` with the full attempt evidence. An owner can then confirm it through a single audited owner-workflow statement (`identity_status='verified_owner_review'`, tier `owner_confirmed`). That records the owner's own check time and URL, in line with the AGENTS.md rule on owner decisions.

### 3.3 Fixes for the specific shortcomings

| Shortcoming | Fix |
|---|---|
| Lever: website beyond the 512 KB cap | Read the hosted page as a stream and stop at the first `main-header-logo` anchor or `</header>` (hard cap 1.5 MB). If the logo links back to `jobs.lever.co`, fall back to ranked footer anchors |
| `http://`-only official sites | Try the `https://` form once and accept it only if that succeeds. Never fetch plain HTTP |
| Greenhouse: redirect discarded | Fetch the hosted board with redirects disabled and record a 3xx `Location` as the declared careers URL, if it is public `https` and not an ATS domain |
| Greenhouse: "first external link" | Rank candidates instead of taking the first. Logo or header first. Reject a denylist of third parties (media, review sites, social, `firststage.co`, file hosts), non-HTML assets, search and query URLs, and deep "about" paths (reduce to the site root). Prefer domains similar to the board or `company_hint`. A **mismatch is escalated**, never accepted |
| Ashby: careers page deeper than `/careers` | Same-site crawl (method B); reproduced success for `wayve` |
| Check-once | Retry state machine (§3.4) |
| Slug-based employer linking | Domain-based linking (§3.5) |

### 3.4 Retry state machine

| Outcome | Next attempt | Terminal after |
|---|---|---|
| `verified` | Re-verify after 90 days, or when the declared website or careers URL changes | — |
| `transient_error` (network, 5xx, timeout) | 1 day → 3 days → 7 days | 4 consecutive, then `exhausted` |
| `rate_limited` | Honour `Retry-After` through a per-host cooldown that persists across runs (M0 logic, now stored) | Never counts toward exhaustion |
| `blocked` (403, challenge) | 14 days → 30 days | 3, then `escalated` |
| `not_corroborated` | 14 days → 30 days → 60 days | 3, then `escalated` |
| `ambiguous` | No automatic retry | Immediately `escalated` |

A new `verifier_version` makes every `exhausted` or `escalated` board due **once**, so method improvements re-evaluate the backlog without hand-editing.

### 3.5 Employer linking by verified identity

- Link a board to an existing employer only when the verified official site's registrable domain equals the employer's `careers_url` or website domain, or when method A verified it from that employer's own `careers_url`.
- If the slugs collide but the domains differ, the board is `ambiguous` and escalated.
- Otherwise create a new employer. Linking an existing employer sets its `watch_status` to `listed_in_feed`, which fixes audit §5.4: Lloyds was registered manually and is still `unverified`.

### 3.6 Scheduling, budgets and roles

- **New unit `jobwatch-identity-verify`** (collector role; writes only `identity_attempts` and the derived columns):
  - runs daily at 04:20, before stage at 04:50;
  - budget: 40 attempts, 200 requests, 24 MB, 0.5 s per host.
- **Queue order:**
  1. watchlist (method A);
  2. `active_uk_relevant` boards by `priority + review` vacancies;
  3. due retries;
  4. stale re-verifications.
- The probe run's inline `verify_limit 15` is removed, so probing and identity no longer compete for one byte budget.
- **Targeted watchlist probing:** method A's matches and the 8 unprobed watchlist boards get an investigation flag (0013 hook). The next probe run takes them first. This is a small change, independent of the identity code.

### 3.7 Activation integration

- The auto-stage gate accepts tiers `bidirectional` and `owner_anchor`.
- `owner_confirmed` boards are staged through the same gates (caps, custom host, evidence, vacancy cap), but only after the owner confirms them.
- `ats_declared` boards are never staged automatically.
- New deferral reason codes: `identity_escalated`, `identity_retry_pending`, `identity_exhausted`. The `identity_not_verified_official` lump becomes specific.

## 4. Testing and rollout

1. **Offline fixtures** for each reproduced failure:
   - Lever page with the logo past 512 KB;
   - Greenhouse 302;
   - Greenhouse inc.com, PDF and search-URL candidates;
   - Ashby depth-2 careers page;
   - `http://` site;
   - an ambiguous slug.
2. **Disposable-PostgreSQL tests:**
   - state machine and backoff;
   - `verifier_version` re-eligibility;
   - domain-based linking and slug collision;
   - gate tiers;
   - cooldown persistence;
   - no effect on existing sources.
3. **Shadow mode (M2a).** The verify unit runs with `--dry-run` against production for at least 2 days. It records nothing and logs the outcome distribution. The owner reviews which of the 45 would verify, and with what evidence.
4. **Writes (M2b).** Enable attempt recording and the derived state. Auto-stage consumes the new tiers under the existing caps (3 per run, 60 boards, 6,000 postings).

## 5. Decisions requested from the owner

1. Accept **owner-anchored evidence** as auto-activation-eligible (method A), including "owner `careers_url` is the board URL"?
2. Accept **Greenhouse redirect + same-site corroboration** as bidirectional? The redirect alone would stay `ats_declared`, i.e. owner review.
3. Is **owner confirmation** of escalated boards a wanted workflow (one audited statement, surfaced in a daily report or MCP)? Or should escalated boards simply wait for retries?
4. Crawl bounds: **4 pages, depth 2, 24 MB per day**. Re-verification every **90 days**.
5. Should method A's watchlist page scan **create** new board rows (e.g. 51D and Resonance), or only flag existing rows?
