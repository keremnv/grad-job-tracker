-- PROPOSAL, not a migration. Assign the next free number at integration, move the file to
-- src/jobwatch/postgres/migrations/ and list identity_history.IDENTITY_TABLES at that number in
-- schema_contract.ADDITIONS. Until then jobwatch.postgres.identity_history does nothing.
--
-- Board identity history: every check, retries, questions for the owner and the owner's answers.
-- It never touches sources, postings or employers, and never pauses anything.
-- Registration reviews (0021) remain a separate history: they say which employer a dataset row describes.
SET LOCAL search_path = jobwatch, pg_catalog;

-- When to look again. Status, evidence and websites stay in the existing columns.
ALTER TABLE discovered_boards
  ADD COLUMN identity_failure_streak integer NOT NULL DEFAULT 0 CHECK (identity_failure_streak >= 0),
  ADD COLUMN identity_next_attempt_at timestamptz;
COMMENT ON COLUMN discovered_boards.identity_next_attempt_at IS
  'Next identity check. NULL with attempts on record means no further automatic check.';

CREATE TABLE identity_attempts (
  attempt_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  board_key text NOT NULL REFERENCES discovered_boards(board_key),
  region text NOT NULL CHECK (region IN ('global','eu')),
  method text NOT NULL CHECK (method IN ('ats_declared','focused_run')),
  acquisition_run text REFERENCES acquisition_runs(acquisition_run_id), -- stored pages behind a focused_run
  status text NOT NULL CHECK (status IN ('verified_official_link','hosted_link_only','unverified_js_or_blocked','domain_mismatch')),
  outcome text NOT NULL CHECK (outcome IN ('verified','ambiguous','not_corroborated','blocked','transient_error')),
  reason text NOT NULL CHECK (reason ~ '^[a-z0-9_]{1,64}$'),
  official_website text NOT NULL,
  careers_url text NOT NULL,
  evidence text NOT NULL,
  requests integer NOT NULL CHECK (requests >= 0),
  bytes_read bigint NOT NULL CHECK (bytes_read >= 0),
  checked_at timestamptz NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  recorded_login text NOT NULL DEFAULT session_user,
  CHECK ((method='focused_run') = (acquisition_run IS NOT NULL)),
  CHECK ((status='verified_official_link') = (outcome='verified'))
);
CREATE INDEX identity_attempts_board ON identity_attempts(board_key, attempt_id DESC);
COMMENT ON TABLE identity_attempts IS 'Append-only. One row per check, including checks that changed nothing. A failed check says nothing about vacancies.';

CREATE TABLE identity_reviews (
  identity_review_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  board_key text NOT NULL REFERENCES discovered_boards(board_key),
  attempt bigint REFERENCES identity_attempts(attempt_id), -- NULL when the owner asks
  reason text NOT NULL CHECK (reason ~ '^[a-z0-9_]{1,64}$'),
  opened_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX identity_reviews_board ON identity_reviews(board_key, identity_review_id DESC);
COMMENT ON TABLE identity_reviews IS 'Append-only questions for the owner about whose board this is.';

CREATE TABLE identity_decisions (
  identity_decision_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  identity_review bigint NOT NULL REFERENCES identity_reviews(identity_review_id),
  board_key text NOT NULL REFERENCES discovered_boards(board_key),
  decision text NOT NULL CHECK (decision IN ('confirm','reject')),
  official_website text NOT NULL CHECK (url_identity(official_website, true) IS NOT NULL),
  wording text NOT NULL CHECK (btrim(wording) <> '' AND length(wording) <= 2000),
  checked_at timestamptz NOT NULL,
  decided_by text NOT NULL CHECK (btrim(decided_by) <> ''),
  decided_login text NOT NULL DEFAULT session_user,
  recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK (checked_at <= recorded_at)
);
CREATE INDEX identity_decisions_board ON identity_decisions(board_key, identity_decision_id DESC);
COMMENT ON TABLE identity_decisions IS
  'Append-only owner answers with the employer page inspected and when. A later answer replaces an earlier one. '
  'Confirming supplies identity only: registration reviews, endpoint validation and caps still apply.';

CREATE TABLE identity_host_cooldowns (
  host text PRIMARY KEY CHECK (host ~ '^[a-z0-9.-]{1,253}$'),
  until timestamptz NOT NULL,
  events integer NOT NULL DEFAULT 1 CHECK (events >= 1)
);
COMMENT ON TABLE identity_host_cooldowns IS 'Hosts that answered 429, kept across runs. Operational state, not evidence.';

-- Histories cannot be edited, even by the schema owner. Registration reviews had grants only.
CREATE FUNCTION reject_history_change() RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
  RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = '55000';
END $$;
REVOKE ALL ON FUNCTION reject_history_change() FROM PUBLIC;
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON identity_attempts FOR EACH ROW EXECUTE FUNCTION reject_history_change();
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON identity_reviews FOR EACH ROW EXECUTE FUNCTION reject_history_change();
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON identity_decisions FOR EACH ROW EXECUTE FUNCTION reject_history_change();
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON employer_registration_reviews FOR EACH ROW EXECUTE FUNCTION reject_history_change();
CREATE TRIGGER audit_owner AFTER INSERT ON identity_decisions FOR EACH ROW EXECUTE FUNCTION audit_owner_change();
CREATE TRIGGER audit_owner AFTER INSERT ON employer_registration_reviews FOR EACH ROW EXECUTE FUNCTION audit_owner_change();

-- The state each gate reads. An open question is the latest one, unanswered and not settled by later proof.
CREATE VIEW board_identity_state AS
SELECT b.board_key, b.identity_status, b.identity_checked_at, b.identity_failure_streak, b.identity_next_attempt_at,
  a.attempt_id AS last_attempt, a.outcome AS last_outcome, a.reason AS last_reason,
  r.identity_review_id, r.reason AS review_reason, r.opened_at,
  (r.identity_review_id IS NOT NULL
    AND NOT EXISTS (SELECT 1 FROM identity_decisions x WHERE x.identity_review = r.identity_review_id)
    AND NOT EXISTS (SELECT 1 FROM identity_attempts x WHERE x.board_key = b.board_key AND x.outcome = 'verified'
                    AND x.recorded_at > r.opened_at)) AS review_open,
  d.identity_decision_id, d.decision, d.official_website AS decided_website, d.wording, d.checked_at AS decision_checked_at
FROM discovered_boards b
LEFT JOIN LATERAL (SELECT * FROM identity_attempts x WHERE x.board_key=b.board_key ORDER BY x.attempt_id DESC LIMIT 1) a ON true
LEFT JOIN LATERAL (SELECT * FROM identity_reviews x WHERE x.board_key=b.board_key ORDER BY x.identity_review_id DESC LIMIT 1) r ON true
LEFT JOIN LATERAL (SELECT * FROM identity_decisions x WHERE x.board_key=b.board_key ORDER BY x.identity_decision_id DESC LIMIT 1) d ON true;

REVOKE ALL ON identity_attempts, identity_reviews, identity_decisions, identity_host_cooldowns, board_identity_state FROM PUBLIC;
GRANT SELECT ON identity_attempts, identity_reviews, identity_decisions, identity_host_cooldowns, board_identity_state
  TO jobwatch_collector, jobwatch_owner;
GRANT INSERT (board_key,region,method,acquisition_run,status,outcome,reason,official_website,careers_url,evidence,requests,bytes_read,checked_at)
  ON identity_attempts TO jobwatch_collector;
GRANT INSERT (board_key,attempt,reason) ON identity_reviews TO jobwatch_collector, jobwatch_owner;
GRANT INSERT (identity_review,board_key,decision,official_website,wording,checked_at,decided_by) ON identity_decisions TO jobwatch_owner;
GRANT INSERT, UPDATE ON identity_host_cooldowns TO jobwatch_collector;
