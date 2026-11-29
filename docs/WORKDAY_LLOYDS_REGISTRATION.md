# Workday: registering Lloyds Banking Group career sites (post-deploy owner runbook)

**Status:** prepared, **not executed**. Run only after the M0+M1 release and migration 0015 are
deployed, and only on an explicit owner instruction. It uses the existing owner source workflow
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
