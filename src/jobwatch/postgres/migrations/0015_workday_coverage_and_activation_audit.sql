-- 0015: Workday career-site sources, separate collection coverage, and discovery/activation audit columns.
--
-- Part 1 (M1, Workday). Admits provider `workday` for owner-registered sources only.
--   Board identity is `tenant.wdN.CareerSite` (one source per career site; a tenant may have
--   several). Workday is not admitted to `discovered_boards` or `discovery_candidates`;
--   Workday discovery and auto-activation are out of scope for this migration.
--
-- Part 2 (M1). `collection_runs.coverage` records enumeration completeness and per-vacancy
--   evidence completeness separately from `absence_safe` (which keeps its meaning: whether
--   absence may be inferred). Empty for collection contracts that record no coverage.
--
-- Part 3 (M0). `discovered_boards` gains:
--   * `probe_truncated`: the probe saw a provider page cap (e.g. Lever limit=100), so the
--     stored counts are lower bounds.
--   * `activation_checked_at` / `activation_reasons`: the latest automatic-activation decision
--     for the board (empty reasons = eligible), so rejections are auditable in SQL.

SET LOCAL search_path = pg_catalog, jobwatch, pg_temp;

ALTER TABLE jobwatch.sources DROP CONSTRAINT sources_provider_check;
ALTER TABLE jobwatch.sources ADD CONSTRAINT sources_provider_check
  CHECK (provider IN ('greenhouse','lever','ashby','workable','workday'));
ALTER TABLE jobwatch.sources ADD CONSTRAINT sources_workday_board_check
  CHECK (provider <> 'workday' OR (
    region = 'global'
    AND board ~ '^[a-z0-9][a-z0-9-]{0,62}\.wd[0-9]{1,3}\.[A-Za-z0-9][A-Za-z0-9_-]{0,127}$'
  ));

ALTER TABLE jobwatch.collection_runs
  ADD COLUMN IF NOT EXISTS coverage jsonb NOT NULL DEFAULT '{}'::jsonb
    CHECK (jsonb_typeof(coverage) = 'object');
GRANT UPDATE (coverage) ON jobwatch.collection_runs TO jobwatch_collector;
COMMENT ON COLUMN jobwatch.collection_runs.coverage IS
  'Enumeration completeness and per-vacancy evidence completeness for this run, recorded separately from absence_safe. Empty when the collection contract records none.';

ALTER TABLE jobwatch.discovered_boards
  ADD COLUMN IF NOT EXISTS probe_truncated boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS activation_checked_at timestamptz,
  ADD COLUMN IF NOT EXISTS activation_reasons text[] NOT NULL DEFAULT '{}';
COMMENT ON COLUMN jobwatch.discovered_boards.probe_truncated IS
  'Latest probe hit a provider page cap; total/UK counts are lower bounds, not complete board counts.';
COMMENT ON COLUMN jobwatch.discovered_boards.activation_reasons IS
  'Latest automatic-activation decision reasons (internal codes). Empty with activation_checked_at set means the board was eligible.';

CREATE OR REPLACE VIEW jobwatch.research_discovered_boards AS
SELECT b.board_key, b.provider, b.board, b.region, b.company_hint,
  b.official_website, b.careers_url, b.uk_hint,
  b.directory_sources, b.directory_provenance,
  b.first_discovered_at, b.last_directory_seen_at,
  b.last_probed_at, b.probe_count, b.probe_status, b.http_status,
  b.total_vacancies, b.uk_vacancies, b.priority_vacancies, b.review_vacancies,
  b.custom_host_urls, b.identity_status, b.identity_checked_at, b.identity_evidence,
  b.source_id, s.status AS source_status,
  (b.source_id IS NULL) AS unknown_employer_board,
  coalesce(c.candidate_count, 0) AS active_candidate_vacancies,
  coalesce(c.priority_candidate_count, 0) AS active_priority_candidates,
  b.probe_truncated, b.activation_checked_at, b.activation_reasons
FROM jobwatch.discovered_boards b
LEFT JOIN jobwatch.sources s ON s.id = b.source_id
LEFT JOIN LATERAL (
  SELECT count(*) AS candidate_count,
         count(*) FILTER (WHERE dc.verdict = 'priority') AS priority_candidate_count
  FROM jobwatch.discovery_candidates dc
  WHERE dc.provider = b.provider AND lower(dc.board) = lower(b.board)
    AND dc.state NOT IN ('dismissed', 'linked_posting')
) c ON true;

-- Cross-site listings: the same Workday requisition listed on several career sites of one
-- tenant. Each listing remains its own source-grounded posting; this view only groups them.
CREATE VIEW jobwatch.posting_cross_listings AS
SELECT v.extra_fields #>> '{workday,cross_site_key}' AS cross_site_key,
  count(*) AS listings,
  array_agg(p.posting_key ORDER BY p.posting_key) AS posting_keys,
  array_agg(DISTINCT p.status) AS statuses,
  min(p.first_seen_at) AS first_seen_at,
  max(p.last_seen_at) AS last_seen_at
FROM jobwatch.postings p
JOIN jobwatch.posting_versions v ON v.id = p.current_version_id
WHERE p.provider = 'workday' AND v.extra_fields #>> '{workday,cross_site_key}' IS NOT NULL
GROUP BY 1;
GRANT SELECT ON jobwatch.posting_cross_listings TO jobwatch_owner, jobwatch_collector;
COMMENT ON VIEW jobwatch.posting_cross_listings IS
  'Groups Workday postings by tenant requisition (extra_fields.workday.cross_site_key). Listings are never merged at ingestion.';
