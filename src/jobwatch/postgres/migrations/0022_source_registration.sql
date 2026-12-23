-- M6b: exact address routing; still candidates, never automatic activation.
SET LOCAL search_path=jobwatch,pg_catalog;

ALTER TABLE sources DROP CONSTRAINT sources_provider_check;
ALTER TABLE sources ADD CONSTRAINT sources_provider_check
  CHECK (provider IN ('greenhouse','ashby','lever','workable','workday','smartrecruiters'));
ALTER TABLE sources ADD CONSTRAINT sources_sr_region_check
  CHECK (provider<>'smartrecruiters' OR region='global');

ALTER TABLE discovered_boards DROP CONSTRAINT discovered_boards_board_key_check;
ALTER TABLE discovered_boards DROP CONSTRAINT discovered_boards_provider_check;
ALTER TABLE discovered_boards ADD CONSTRAINT discovered_boards_board_key_check
  CHECK (board_key ~ '^(greenhouse|ashby|lever|workable|workday|smartrecruiters):[a-z0-9_.-]+$');
ALTER TABLE discovered_boards ADD CONSTRAINT discovered_boards_provider_check
  CHECK (provider IN ('greenhouse','ashby','lever','workable','workday','smartrecruiters'));
ALTER TABLE discovered_boards ADD CONSTRAINT discovered_boards_workday_board_check
  CHECK (provider<>'workday' OR (region='global' AND board ~ '^[a-z0-9][a-z0-9-]{0,62}\.wd[0-9]{1,3}\.[A-Za-z0-9][A-Za-z0-9_-]{0,127}$'));
ALTER TABLE discovered_boards ADD CONSTRAINT discovered_boards_sr_region_check
  CHECK (provider<>'smartrecruiters' OR region='global');

-- Each registration has one exact-address route under this policy. Conflicting
-- region/case scopes are refused rather than rewriting a prior namespace.
CREATE TABLE employer_registration_board_links (
  registration text PRIMARY KEY REFERENCES employer_registrations(registration_id),
  board_key text NOT NULL REFERENCES discovered_boards(board_key),
  routing_policy text NOT NULL CHECK (routing_policy<>''),
  recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX employer_registration_board_links_board ON employer_registration_board_links(board_key);
REVOKE ALL ON employer_registration_board_links FROM PUBLIC,jobwatch_owner,jobwatch_collector;
GRANT SELECT, INSERT ON employer_registration_board_links TO jobwatch_collector;
GRANT SELECT ON employer_registration_board_links TO jobwatch_owner;
DO $$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['jobwatch_chat_readonly','jobwatch_embedding_writer',
    'jobwatch_agent_readonly','jobwatch_agent_owner','jobwatch_calendar_reader','jobwatch_agent_evidence']
  LOOP
    IF EXISTS (SELECT FROM pg_roles WHERE rolname=role_name) THEN
      EXECUTE format('REVOKE ALL ON jobwatch.employer_registration_board_links FROM %I',role_name);
    END IF;
  END LOOP;
END $$;
COMMENT ON TABLE employer_registration_board_links IS 'Exact syntactic board-address routing from immutable registrations; not proof of employer identity, endpoint validity or monitoring authority.';
