-- 0016: M2 retryable, official-careers-page-anchored identity verification.
--
-- * identity_attempts           append-only history: one row per verification attempt (board) or
--                               employer careers-page scan, with redirect chain, pages, outcome and
--                               exact evidence. Never updated or deleted.
-- * identity_host_cooldowns     persistent per-host Retry-After / 429 cooldowns across runs.
-- * identity_reviews            append-only owner-review requests for ambiguous/escalated boards.
-- * identity_review_decisions   append-only owner decisions (confirm/reject), audited.
-- * discovered_boards           derived current identity state (tier, retry schedule, employer link).
--
-- Identity failure only blocks activation. Nothing here pauses, deletes or alters sources,
-- postings or vacancy evidence.

ALTER TABLE jobwatch.discovered_boards DROP CONSTRAINT discovered_boards_identity_status_check;
ALTER TABLE jobwatch.discovered_boards ADD CONSTRAINT discovered_boards_identity_status_check
  CHECK (identity_status IN ('not_checked','verified_official_link','verified_owner_anchor',
    'hosted_link_only','unverified_js_or_blocked','domain_mismatch','escalated','exhausted'));

ALTER TABLE jobwatch.discovered_boards
  ADD COLUMN IF NOT EXISTS identity_tier text NOT NULL DEFAULT 'none'
    CHECK (identity_tier IN ('none','ats_declared','bidirectional','owner_anchor')),
  ADD COLUMN IF NOT EXISTS identity_attempt_count integer NOT NULL DEFAULT 0 CHECK (identity_attempt_count >= 0),
  ADD COLUMN IF NOT EXISTS identity_failure_streak integer NOT NULL DEFAULT 0 CHECK (identity_failure_streak >= 0),
  ADD COLUMN IF NOT EXISTS identity_next_attempt_at timestamptz,
  ADD COLUMN IF NOT EXISTS identity_reason text NOT NULL DEFAULT '' CHECK (identity_reason ~ '^[a-z0-9_]{0,64}$'),
  ADD COLUMN IF NOT EXISTS identity_verifier_version text NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS identity_last_attempt_id bigint,
  ADD COLUMN IF NOT EXISTS identity_domain text NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS employer_id bigint REFERENCES jobwatch.employers(id);

-- Existing evidence keeps its meaning: a stored bidirectional link is the bidirectional tier;
-- a hosted-link-only result is an ATS-declared (one-directional) claim.
UPDATE jobwatch.discovered_boards SET identity_tier = 'bidirectional' WHERE identity_status = 'verified_official_link';
UPDATE jobwatch.discovered_boards SET identity_tier = 'ats_declared' WHERE identity_status = 'hosted_link_only';

CREATE INDEX IF NOT EXISTS discovered_boards_identity_due
  ON jobwatch.discovered_boards (identity_next_attempt_at ASC NULLS FIRST)
  WHERE source_id IS NULL;

CREATE TABLE jobwatch.identity_attempts (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  board_key text REFERENCES jobwatch.discovered_boards(board_key),
  employer_id bigint REFERENCES jobwatch.employers(id),
  verifier_version text NOT NULL CHECK (btrim(verifier_version) <> ''),
  method text NOT NULL CHECK (method IN ('owner_anchor','ats_declared_crawl','watchlist_scan')),
  anchor_kind text NOT NULL CHECK (anchor_kind IN ('owner_recorded','ats_redirect','ats_header_link',
    'ats_api_website','ats_hosted_link','none')),
  anchor_url text NOT NULL DEFAULT '',
  redirect_chain jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(redirect_chain) = 'array'),
  pages jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(pages) = 'array'),
  outcome text NOT NULL CHECK (outcome IN ('verified','not_corroborated','ambiguous','blocked',
    'rate_limited','transient_error','scanned')),
  tier text NOT NULL DEFAULT 'none' CHECK (tier IN ('none','ats_declared','bidirectional','owner_anchor')),
  reason_code text NOT NULL CHECK (reason_code ~ '^[a-z0-9_]{1,64}$'),
  official_domain text NOT NULL DEFAULT '',
  evidence jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(evidence) = 'object'),
  conflicts jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(conflicts) = 'array'),
  requests integer NOT NULL DEFAULT 0 CHECK (requests >= 0),
  bytes bigint NOT NULL DEFAULT 0 CHECK (bytes >= 0),
  started_at timestamptz NOT NULL,
  finished_at timestamptz NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  actor text NOT NULL DEFAULT nullif(current_setting('jobwatch.actor', true),'') CHECK (btrim(actor) <> ''),
  CHECK (board_key IS NOT NULL OR (method = 'watchlist_scan' AND employer_id IS NOT NULL)),
  CHECK (finished_at >= started_at)
);
CREATE INDEX identity_attempts_board ON jobwatch.identity_attempts (board_key, id DESC);
CREATE INDEX identity_attempts_employer_scan ON jobwatch.identity_attempts (employer_id, id DESC) WHERE method = 'watchlist_scan';
COMMENT ON TABLE jobwatch.identity_attempts IS
  'Append-only identity verification history. Each row is one attempt with its redirect chain, fetched official pages, '
  'outcome and exact evidence. Conflicting results are separate rows; nothing is overwritten. A failed attempt is never '
  'evidence about vacancies.';

ALTER TABLE jobwatch.discovered_boards
  ADD CONSTRAINT discovered_boards_identity_last_attempt_fk
  FOREIGN KEY (identity_last_attempt_id) REFERENCES jobwatch.identity_attempts(id);

CREATE TABLE jobwatch.identity_host_cooldowns (
  host text PRIMARY KEY CHECK (host ~ '^[a-z0-9.-]{1,253}$'),
  cooldown_until timestamptz NOT NULL,
  reason_code text NOT NULL CHECK (reason_code ~ '^[a-z0-9_]{1,64}$'),
  retry_after_s integer CHECK (retry_after_s IS NULL OR retry_after_s >= 0),
  events integer NOT NULL DEFAULT 1 CHECK (events >= 1),
  first_set_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  last_set_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
COMMENT ON TABLE jobwatch.identity_host_cooldowns IS
  'Per-host cooldowns from HTTP 429 / Retry-After, honoured across verification runs.';

CREATE TABLE jobwatch.identity_reviews (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  board_key text NOT NULL REFERENCES jobwatch.discovered_boards(board_key),
  attempt_id bigint NOT NULL REFERENCES jobwatch.identity_attempts(id),
  reason_code text NOT NULL CHECK (reason_code ~ '^[a-z0-9_]{1,64}$'),
  opened_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (attempt_id)
);
COMMENT ON TABLE jobwatch.identity_reviews IS
  'Append-only owner-review requests for boards whose identity evidence is ambiguous or escalated. A newer request for the '
  'same board supersedes an older undecided one.';

CREATE TABLE jobwatch.identity_review_decisions (
  id uuid PRIMARY KEY,
  review_id bigint NOT NULL UNIQUE REFERENCES jobwatch.identity_reviews(id),
  board_key text NOT NULL REFERENCES jobwatch.discovered_boards(board_key),
  decision text NOT NULL CHECK (decision IN ('confirm','reject')),
  checked_at timestamptz NOT NULL,
  evidence_url text NOT NULL CHECK (jobwatch.url_identity(evidence_url, true) IS NOT NULL),
  wording text NOT NULL DEFAULT '' CHECK (length(wording) <= 2000),
  actor text NOT NULL DEFAULT nullif(current_setting('jobwatch.actor', true),'') CHECK (btrim(actor) <> ''),
  recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK (checked_at <= recorded_at)
);
COMMENT ON TABLE jobwatch.identity_review_decisions IS
  'Append-only owner identity decisions with the owner''s own check time and official URL. Manual confirmation is an '
  'exception path; it never bypasses activation caps or validation.';
CREATE TRIGGER audit_owner AFTER INSERT OR UPDATE OR DELETE ON jobwatch.identity_review_decisions
  FOR EACH ROW EXECUTE FUNCTION jobwatch.audit_owner_change();

CREATE FUNCTION jobwatch.reject_identity_history_change() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
  RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
END $$;
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON jobwatch.identity_attempts
  FOR EACH ROW EXECUTE FUNCTION jobwatch.reject_identity_history_change();
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON jobwatch.identity_reviews
  FOR EACH ROW EXECUTE FUNCTION jobwatch.reject_identity_history_change();
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON jobwatch.identity_review_decisions
  FOR EACH ROW EXECUTE FUNCTION jobwatch.reject_identity_history_change();

-- Current owner identity state per board: the latest review, its decision (if any), and whether
-- a newer undecided review is open. Gates read this; nothing is stored twice.
CREATE VIEW jobwatch.board_identity_reviews AS
SELECT r.id AS review_id, r.board_key, r.attempt_id, r.reason_code, r.opened_at,
  d.id AS decision_id, d.decision, d.checked_at AS decision_checked_at, d.evidence_url AS decision_evidence_url,
  d.actor AS decided_by, d.recorded_at AS decided_at,
  (d.id IS NULL AND NOT EXISTS (SELECT 1 FROM jobwatch.identity_reviews n
     WHERE n.board_key = r.board_key AND n.id > r.id)) AS is_open,
  (d.id IS NULL AND EXISTS (SELECT 1 FROM jobwatch.identity_reviews n
     WHERE n.board_key = r.board_key AND n.id > r.id)) AS superseded
FROM jobwatch.identity_reviews r
LEFT JOIN jobwatch.identity_review_decisions d ON d.review_id = r.id;

CREATE VIEW jobwatch.research_identity_attempts AS
SELECT a.id, a.board_key, a.employer_id, e.slug AS employer_slug, a.verifier_version, a.method, a.anchor_kind,
  a.anchor_url, a.redirect_chain, a.pages, a.outcome, a.tier, a.reason_code, a.official_domain,
  a.evidence, a.conflicts, a.requests, a.bytes, a.started_at, a.finished_at, a.actor
FROM jobwatch.identity_attempts a
LEFT JOIN jobwatch.employers e ON e.id = a.employer_id;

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
  b.probe_truncated, b.activation_checked_at, b.activation_reasons,
  b.identity_tier, b.identity_attempt_count, b.identity_failure_streak, b.identity_next_attempt_at,
  b.identity_reason, b.identity_verifier_version, b.identity_last_attempt_id, b.identity_domain, b.employer_id,
  rv.review_id AS identity_review_id, rv.is_open AS identity_review_open, rv.decision AS identity_owner_decision,
  rv.decision_evidence_url AS identity_owner_evidence_url
FROM jobwatch.discovered_boards b
LEFT JOIN jobwatch.sources s ON s.id = b.source_id
LEFT JOIN LATERAL (
  SELECT count(*) AS candidate_count,
         count(*) FILTER (WHERE dc.verdict = 'priority') AS priority_candidate_count
  FROM jobwatch.discovery_candidates dc
  WHERE dc.provider = b.provider AND lower(dc.board) = lower(b.board)
    AND dc.state NOT IN ('dismissed', 'linked_posting')
) c ON true
LEFT JOIN LATERAL (
  SELECT v.review_id, v.is_open, v.decision, v.decision_evidence_url FROM jobwatch.board_identity_reviews v
  WHERE v.board_key = b.board_key AND NOT v.superseded ORDER BY v.review_id DESC LIMIT 1
) rv ON true;

-- Collector runs the verifier: it appends attempts/reviews and maintains derived board state.
GRANT SELECT, INSERT ON jobwatch.identity_attempts, jobwatch.identity_reviews TO jobwatch_collector;
GRANT SELECT, INSERT, UPDATE ON jobwatch.identity_host_cooldowns TO jobwatch_collector;
GRANT SELECT ON jobwatch.identity_review_decisions, jobwatch.board_identity_reviews,
  jobwatch.research_identity_attempts TO jobwatch_collector;
-- Owner reads everything and records decisions; it never edits verifier history.
GRANT SELECT ON jobwatch.identity_attempts, jobwatch.identity_reviews, jobwatch.identity_host_cooldowns,
  jobwatch.board_identity_reviews, jobwatch.research_identity_attempts TO jobwatch_owner;
GRANT SELECT, INSERT ON jobwatch.identity_review_decisions TO jobwatch_owner;
