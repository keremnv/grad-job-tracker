# M0 Discovery Hardening and M1 Workday Support: Implementation Report

**Date:** 29 November 2026 · **Branch:** `feat/discovery-m0-m1-workday` (from `main` @ `bc6286f`) · **Status:** implemented and tested, **not deployed**
**Inputs:** `docs/DISCOVERY_COVERAGE_AUDIT_20261129.md` (audit, plus owner decisions in §10)

## 1. M0: discovery and activation hardening

| Finding (audit §4–5) | Change |
|---|---|
| Any HTTP 429 aborted the whole probe run | `DiscoveryRateLimitError` now carries `host` and a parsed `Retry-After`; the HTTP helpers raise it with headers. **Provider 429:** if `Retry-After` ≤ 30 s, wait once and retry, otherwise skip only that provider for the rest of the run. **Identity-site 429** (employer or hosted page): skip that identity check, keep `identity_status='not_checked'` (retried later), keep probing. The run halts only when every provider in the batch is limited. A rate-limited board is not blamed: no probe state or backoff is written. |
| Lever truncation computed, never stored | `discovered_boards.probe_truncated`; summary `truncated_pages`. |
| Failed staged candidates blocked the per-run cap forever | `auto_candidate_states()` classifies candidates as `pending` (counts against the cap), `retryable` (failed < 3 times) or `exhausted` (never retried, never blocking). Validation order: new candidates, then refreshes, then bounded retries. |
| Deferral reasons discarded | Every evaluated board gets its full reason list (gates are evaluated even when the cap is reached). Non-dry runs store `activation_checked_at` and `activation_reasons` on `discovered_boards` (visible in `research_discovered_boards`). Run logs carry reason-code counts. |
| Deactivation safeguards unscheduled | New `jobwatch-auto-deactivation-report` service and timer (daily 05:30 UTC). It is **dry-run by construction**: collector role, `SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY`, `run_operation` never passes `--apply`, and the phase rejects `--apply`. Pausing is a separate explicit phase (`--phase deactivate --apply`). |
| Capacity decisions lacked evidence (owner decision 3) | Stage, activate and report runs emit `capacity`: monitored and listed counts, caps and utilisation %. `run_operation` records `child_cpu_seconds` and `child_max_rss_kb` for **every** operation. Allowlisting accepts only `[a-z][a-z0-9_]*` codes and numeric fields. |

Fleet caps are unchanged (60 boards / 6,000 postings, 3 activations per run).

## 2. M1: Workday through published standards

**Module:** `src/jobwatch/workday.py`, tenant-generic. Wired into `feeds.collect_board`, `collection.fetch_records`/`replay_native`/`normalize_v1`, `material.py`, `publisher`, `endpoints.check_endpoint` and `identity.POSTING_KEY`.

- **Source identity.** One source per career site: board `tenant.wdN.Site` (e.g. `lbg.wd3.Graduate_careers`), host `tenant.wdN.myworkdayjobs.com`. A schema CHECK enforces the form and `region='global'`. Multiple sites per tenant are supported.
- **Enumeration.** The robots-advertised `/{Site}/siteMap.xml`. DTDs and sitemap indexes are refused. Every `<loc>` is validated against the tenant host and site. Conflicting URLs for one posting id fail the run.
- **Vacancy evidence.** schema.org `JobPosting` JSON-LD from each job page. Retained raw evidence is `{job_url, sitemap_url, json_ld}`, with the original JSON-LD unmodified. Title and description are HTML-unescaped once in the normalised snapshot only.
- **Stable identity.** posting key `workday:<tenant.wdn.site>:<posting id>`, where the posting id is the final `_` segment of the job URL (e.g. `163351-1`). It is unaffected by title or location changes in the URL slug.
- **Three properties recorded separately** (`collection_runs.coverage`, migration 0015):
  - `enumeration.status`: `below_known_cap_unverified` or `at_known_cap_possibly_truncated`. Workday sitemaps stop at 100 URLs: LBG_Careers lists 100 of 109, NVIDIA 100 of 2,000.
  - `vacancy_evidence`: counts of complete and partial postings (missing fields named), plus `no_job_posting`, `gone_since_enumeration`, `unavailable` and `malformed`. Each posting also carries `extra_fields.workday.evidence_completeness`.
  - `absence`: `absence_safe=false`, basis `sitemap_absence_is_not_closure`. The publisher rejects any Workday observation claiming absence safety.
- **Positive-only.** A vacancy missing from the sitemap stays `listed`. A missing sitemap, or a 429, fails the run (nothing is published). More than max(2, 10%) unavailable or malformed pages also fails it.
- **Bot challenges.** An edge bot challenge (`Cf-Mitigated: challenge`) is classified explicitly and **never circumvented**: the run fails closed.
- **Duplicates across sites.** Each listing stays its own posting. `extra_fields.workday.cross_site_key = workday:<tenant>:<requisition id>` (from JSON-LD `identifier.value`, never guessed), and the view `jobwatch.posting_cross_listings` groups listings.
- **Deadline evidence.** `validThrough` and `datePosted` are stored in `source_dates`. `validThrough` is **not** emitted as a deadline claim: calendar trust is reserved for `application_deadline`, and a valued untrusted claim would only add calendar warnings. Prose deadline extraction runs on the description as for every provider.
- **Suitability separation.** Every enumerated vacancy is collected and screened as before. Nothing is excluded at ingestion; for example, "Head of Operations" is collected (tested).
- **Auto-activation.** Workday is rejected as `unsupported_provider`; activation goes through the owner workflow only (`docs/WORKDAY_LLOYDS_REGISTRATION.md`).

## 3. Migration 0015 (`0015_workday_coverage_and_activation_audit.sql`)

- `sources`: provider adds `workday`; `sources_workday_board_check`.
- `collection_runs.coverage jsonb NOT NULL DEFAULT '{}'`, plus collector `UPDATE(coverage)`.
- `discovered_boards`: `probe_truncated`, `activation_checked_at`, `activation_reasons`; `research_discovered_boards` re-created with the three columns appended.
- New view `posting_cross_listings` (owner and collector SELECT).

Additive only. Existing rows get defaults and existing digests are unchanged (coverage is digested only when non-empty). The legacy importer plan records `coverage: {}`.

## 4. Tests

| Suite | Result |
|---|---|
| Offline (`unittest discover -s tests`) | **376 passed** (was 351): `test_workday.py` (16), `test_discovery_hardening.py` (9) |
| Disposable PostgreSQL 17 (`scripts/test_postgres.sh`) | **232 passed, 2 skipped** (was 224 + 2 optional local-model skips): `test_discovery_m0_m1_pg.py` (8) |

The new integration tests cover:
- host-scoped 429s, and identity 429s keeping `not_checked`;
- a short Retry-After honoured once, a long one not waited, all-limited halts;
- Lever truncation persisted;
- exhausted candidates not blocking staging, bounded retries, and decisions persisted while dry runs write nothing;
- the deactivation report's session refusing writes;
- the Workday schema CHECK;
- endpoint validation, activation and positive-only publication with coverage;
- cross-site grouping;
- sitemap absence not producing `not_seen`;
- a blocked sitemap failing without publishing;
- Workday never auto-activatable.

Existing tests changed: `test_schema` (pins the new view); `test_embeddings` (the before/after migration row comparison now drops the new defaulted `coverage` column, following its existing `search_sym_tsv` handling).

**Live, read-only checks:**
- The Lloyds sitemaps, robots.txt and one JobPosting page match the fixtures' shape.
- From this workstation, Python urllib receives a Cloudflare challenge (HTTP 429 with `Cf-Mitigated: challenge`), while curl does not.
- **From the production host, one Python-stdlib request got HTTP 200** for the Graduate_careers sitemap.

## 5. Remaining risks

1. **Bot-challenge exposure.** Cloudflare treats clients differently. Production is not challenged today but could be later. The adapter fails closed and logs a failed run. Watch for repeated Workday `collection_failed` runs; never circumvent a challenge.
2. **LBG_Careers enumeration is incomplete** (100 of 109) and recorded as such. Recovering the rest needs an undocumented API, which is excluded by decision. Graduate, Undergraduate and Higher Apprentice sites are below the cap.
3. **Request cost.** One page per vacancy per collection: about 170 requests a day for the four Lloyds sites, with 0.5 s spacing, ~4–5 MB. This is fine for one tenant; many tenants need change-detected refreshes (M4).
4. **"End Date" prose** in Lloyds descriptions is not matched by the shared deadline extractor. Widening it would change extraction, and create new versions, for every provider, so it is deferred. `source_dates.validThrough` holds the structured date.
5. **`run_operation` resource figures** are peak RSS and CPU across child processes per operation (Linux KiB), not per-request measurements.
6. **The agent-evidence provider allowlist** (0012 and `agent_evidence.py`) does not yet include `workday`. Agent submissions about Workday vacancies use `other`.
7. **Employer linking by slug** in auto-activation is unchanged (M2 scope).

## 6. Recommended deployment sequence (requires a separate owner instruction)

1. Review and merge the branch; build **both** artifacts (app and agent MCP runtime) from the merge commit. The agent runtime needs the new posting-key pattern.
2. Take a fresh pre-deploy backup (`jobwatch-backup.service`) and confirm the receipt.
3. Pause the guarded timers, discovery and auto-activation units, and the MCP units, as in the previous release procedure.
4. Install both releases (`deploy_release.py`, `install_agent_runtime.py`).
5. **Apply migration 0015 before re-enabling any timer.** The new probe and stage code writes the 0015 columns. Then run `jobwatch-pg-ops readiness --phase operational`.
6. Restore the previous unit and timer set. Then `systemctl daemon-reload` and `systemctl enable --now jobwatch-auto-deactivation-report.timer`; run it once and confirm `dry_run: true` and `paused_count: 0` in the log.
7. Run `jobwatch-mcp-health.service`, check CloudWatch alarms, then observe one discover-probe and one auto pass (new `rate_limited_providers`, `deferral_reasons` and `capacity` fields).
8. Only then, on an explicit instruction, run `docs/WORKDAY_LLOYDS_REGISTRATION.md`: validate each site first (`source check` publishes nothing), then activate.

**Rollback:** previous release symlink. Migration 0015 is additive, and the previous code ignores the new columns and view.

## 7. Production deployment record (29 November 2026)

| Step | Result |
|---|---|
| Merge | `main` fast-forwarded to `a38b15eb946d1ddc8335eedc0e29ef2b47b579b0` and pushed |
| Rollback compatibility (pre-deploy) | Previous code `bc6286f` run against a 0015 schema: 222/224 disposable-PG tests pass. The 2 failures are test pins (view set; before/after row comparison). The old frozen-Git importer additionally needs the one-line `coverage` plan fix; it is an import/rehearsal tool, not a production operation |
| Artifacts | app `c23b1807…9e40`, agent `c4ae9d02…a361`; **retained** in S3 `artifacts/` (SSE, versioned) |
| Pre-deploy backup | `backups/2026/11/29/3757dc4d7c3548fe89047323ba7899f6.dump` (completed 15:49:07 UTC, receipt and manifest confirmed) |
| Writer pause | collect, backup, discover-probe, discover-refresh, auto-activate, corroborator, calendar timer/path disabled; no writer service active |
| App install → migration | `current` → `a38b15e`, then **0015 applied at 15:49:45 UTC with all writers disabled**. Verified version 15, columns, view, provider CHECK and collector grant. Counts unchanged (37 monitored / 2,854 listed); new columns empty before any new code ran |
| Agent runtime | `a38b15e` installed; agent services and tunnels restored to their exact prior states (evidence tunnel remains disabled) |
| Timers | 8 writer units restored; `jobwatch-auto-deactivation-report.timer` enabled (05:30 UTC) |
| Verification | deactivation report `dry_run: true`, `flagged 0`, `paused 0`; discovery probe 100 boards, 117 requests, 14.2 MB, 68 s, no 429s, peak RSS 48 MB; activation **stage dry run** (no writes): 47 evaluated, 2 eligible (`ashby:fleetcraft`, `ashby:maki`, newly verified), 45 `identity_not_verified_official`; mcp-health and backup-health success; no failed units; all 6 CloudWatch alarms OK |
| Not done (by instruction) | No sources paused; Lloyds registration not run (0 Workday sources) |

**Rollback (code only; 0015 stays, previous code is compatible):** disable the writer timers as above, then
`ln -sfn /opt/jobwatch/releases/bc6286f9ce5fcfd45ab990a980a5d1ac7257c353 /opt/jobwatch/.next && mv -T /opt/jobwatch/.next /opt/jobwatch/current`.
Copy that release's `infra/aws/systemd/*` to `/etc/systemd/system/`, `systemctl daemon-reload`, and disable `jobwatch-auto-deactivation-report.timer`.
For the agent runtime, reinstall the retained `bc6286f` release with `install_agent_runtime.py` (units disabled first), or repoint `/opt/jobwatch-agent-runtime` and `/opt/jobwatch-tunnel` to `/opt/jobwatch-agent/releases/bc6286f…/{venv,tunnel}`.
Then re-enable the recorded timers (`/root/jobwatch-deploy-a38b15e…/enabled_writer_units`). Both previous release directories are present and their venvs import cleanly.
