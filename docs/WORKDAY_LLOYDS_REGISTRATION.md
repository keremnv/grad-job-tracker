# Workday: registering Lloyds Banking Group career sites (post-deploy owner runbook)

**Status:** **executed 29 Nov 2026** on the owner's explicit authorisation; see the execution record at the end. The
steps below remain the procedure for any further Workday career site. It uses the existing owner source workflow
(`docs/POSTGRESQL_OWNER_WORKFLOWS.md`). Workday auto-activation stays off by design.

## Scope decision (owner, 29 Nov 2026)

| Career site | Board | Include | Evidence (29 Nov 2026) |
|---|---|---|---|
| LBG_Careers | `lbg.wd3.LBG_Careers` | Yes | 100 sitemap URLs vs 109 jobs reported by the site; sitemap at the known 100-URL cap, so enumeration is `at_known_cap_possibly_truncated` |
| Graduate_careers | `lbg.wd3.Graduate_careers` | Yes | 16 sitemap URLs = 16 jobs |
| Undergraduate_careers | `lbg.wd3.Undergraduate_careers` | Yes | 29 jobs |
| LBG_HigherApprenticeCareers | `lbg.wd3.LBG_HigherApprenticeCareers` | Yes | 23 sitemap URLs (Edinburgh, Bristol, Leeds, Manchester, Birmingham, London) |
| Lloyds_Technology_Centre | — | **No** | All 43 sitemap URLs are located at `Hyderabad-Knowledge-Park-Tower-2` (India); no UK vacancies |
| LBG_Singapore, USA_Careers, broadbean_external | — | No | Excluded by owner decision |

**Identity evidence:** the official page `https://www.lloydsbankinggroup.com/careers.html` links
`https://lbg.wd3.myworkdayjobs.com/LBG_Careers/…`. The tenant's `robots.txt` advertises
`siteMap.xml` for each listed site and allows those paths. Record the actual check time when you run
the steps below; the dates above are not a substitute for a fresh check.

## Steps

1. Re-check the official careers page link and the tenant `robots.txt` in a browser, and note the time.
2. Register the four sources as `candidate` (owner role, one audited transaction):

```sql
BEGIN;
SET LOCAL jobwatch.actor = 'owner:<name>';
WITH emp AS (SELECT id FROM jobwatch.employers WHERE slug = 'lloyds-banking-group')
INSERT INTO jobwatch.sources(provider, board, region, employer_id, status, validation_url,
  mapping_verified_at, mapping_verified_by, mapping_evidence, discovered_by)
SELECT 'workday', b, 'global', emp.id, 'candidate', 'https://www.lloydsbankinggroup.com/careers.html',
  :'checked_at'::timestamptz, 'owner:<name>',
  'Official careers page https://www.lloydsbankinggroup.com/careers.html links lbg.wd3.myworkdayjobs.com; '
  || 'tenant robots.txt advertises this career site''s siteMap.xml (checked ' || :'checked_at' || ')',
  'owner:workday-m1'
FROM emp, unnest(ARRAY['lbg.wd3.LBG_Careers','lbg.wd3.Graduate_careers',
                       'lbg.wd3.Undergraduate_careers','lbg.wd3.LBG_HigherApprenticeCareers']) AS b
RETURNING id, board;
-- Expect exactly 4 rows; ROLLBACK otherwise.
COMMIT;
```

3. Validate each endpoint (collector role; live sitemap + JSON-LD; publishes nothing):
   `jobwatch-pg-ops source check <source_id> --actor operator:<name>`.
   Expect `status: validated`, `absence_safe: false`, and a `coverage` object. Inspect
   `coverage.enumeration.status` and the `vacancy_evidence` counts.
4. Activate (owner role): `jobwatch-pg-ops source activate <source_id> --check-run <run_id> --actor owner:<name>`.
5. The next 06:15 UTC collection publishes positive-only. Verify:
   - `SELECT coverage FROM jobwatch.collection_runs WHERE source_id = <id> ORDER BY run_order DESC LIMIT 1;`
   - `SELECT * FROM jobwatch.posting_cross_listings;` (requisitions listed on several sites)
   - MCP `search(query="Lloyds graduate scheme")` returns the Graduate_careers vacancies.

**Rollback:** pause the source (`UPDATE jobwatch.sources SET status='paused' …` in an audited owner
transaction). Historical postings and versions are preserved.

**Fleet caps:** the four sources count toward the 60 monitored boards (37 → 41).

## Execution record (29 November 2026)

Authorised by the owner for the four agreed UK sites, with each site validated independently and activated only if it passed.

**Validation criteria (applied per site; all four passed):**

1. **Identity.** The official careers page links the tenant, the tenant `robots.txt` advertises this site's `siteMap.xml`, and every JobPosting names the hiring organisation.
2. **Enumeration.** The sitemap parses as a plain `urlset`, with every URL a job page on the configured host and site, and `job_urls > 0`.
3. **Extraction.** JobPosting JSON-LD is found on every page. The check fails if any page is `unavailable` or `malformed`.
4. **Stable identifiers.** Posting IDs are unique, and the same set appears in a second sitemap fetch.
5. **Captured equals enumerated.** `vacancies = complete + partial`, and the captured count is at least `job_urls - gone - no_job_posting`.
6. **Semantics.** `absence_safe` is false in both the run and the coverage record.
7. **Request volume** is bounded and recorded.

The identity re-check ran from the production host at 2026-11-29T17:35:30Z. `https://www.lloydsbankinggroup.com/careers.html` links
`https://lbg.wd3.myworkdayjobs.com/lbg_Careers`; Workday site paths are case-insensitive. `robots.txt` advertises all four
sitemaps and disallows only `/refreshFacet/`. A fresh backup was taken first (`jobwatch-backup.service` succeeded, 17:35 UTC).

| Source | Board | Check run | Sitemap jobs | Captured | Evidence | Enumeration | Requests / bytes / time |
|---|---|---|---|---|---|---|---|
| 47 | `lbg.wd3.LBG_Careers` | `74fc53ba…` | 100 | 100 | 100 complete | **`at_known_cap_possibly_truncated`** (site reported 109 earlier) | 101 / 2.26 MB / 92 s |
| 48 | `lbg.wd3.Graduate_careers` | `a170e078…` | 16 | 16 | 16 complete | `below_known_cap_unverified` | 17 / 0.38 MB / 15 s |
| 49 | `lbg.wd3.Undergraduate_careers` | `b556ad2c…` | 29 | 29 | 29 complete | `below_known_cap_unverified` | 30 / 0.64 MB / 26 s |
| 50 | `lbg.wd3.LBG_HigherApprenticeCareers` | `f06bfd51…` | 23 | 23 | 23 complete | `below_known_cap_unverified` | 24 / 0.64 MB / 25 s |

- The hiring organisation is `LLOYDS BANK PLC` on all 168 vacancies, and every location is in the United Kingdom.
- All four sources were activated as owner against their check runs.
- The initial collection published 168 postings (run IDs `380196f3…`, `03871f2b…`, `73563280…`, `c0b4bad4…`), all positive-only.

**Post-activation verification:**

- **Enumeration vs database:** a fresh sitemap matched the listed postings exactly on every site (0 missing, 0 extra).
- **Cross-listings:** 14 requisitions appear on both `LBG_Careers` and `LBG_HigherApprenticeCareers`. Each listing stays a separate posting, and they are linked in `posting_cross_listings`. The view has 154 rows because it covers every requisition; filter on `listings > 1`.
- **Deadlines:** `validThrough` is stored in `source_dates` for all 168 postings (e.g. Graduate schemes: posted 2026-11-20, `validThrough` 2026-12-14). It is **not** a deadline claim.
  - 0 structured `application_deadline` claims were created.
  - 83 postings carry description-derived wording, e.g. "Apply soon, as our schemes may close early…". This is unstructured and has no date.
  - The calendar report shows no Workday entries.
- **Screening** (retrieval heuristic only; nothing is excluded at ingestion):

  | Site | Priority | Review | Excluded |
  |---|---|---|---|
  | Graduate | 10 | 3 | 3 |
  | Undergraduate | 0 | 2 | 27 |
  | Higher Apprentice | 0 | 0 | 23 |
  | LBG_Careers | 1 | 4 | 95 |

- **Retrieval:** SQL (owner and `jobwatch_agent_readonly`), `jobwatch-pg-ops search` (`fts_symbol`, `bm25`) and the research-MCP core all return Workday postings.
  - Tested through the research-MCP core: `sql_query`, `search` (`fts_symbol`, `bm25_prefiltered`, and the default) and `inspect_evidence`, run as `jobwatch-agent-read`. MCP rejects full-corpus `bm25` by design.
  - `inspect_evidence` shows `json_ld`, `validThrough` and `cross_site_key`.
- **Fleet:**
  - 41/60 boards (68.3%) and 3,022/6,000 listed postings (50.4%).
  - The deactivation report is a dry run with 0 flagged.
  - The daily collection adds about 172 requests, about 3.9 MB and about 160 s; the collect timeout is 45 min.
  - Per-source collection used at most 43 MB RSS and 2.7 s CPU.
- **Health:** MCP and backup health passed, there are no failed units, and the calendar service last succeeded with 3 fresh feeds. The latest publish runs for the other providers (ashby 19, greenhouse 11, lever 2, workable 5) all show `published`.
- **Employer:** `lloyds-banking-group.watch_status` remains `unverified`. That is an owner-curated field and was not changed.
