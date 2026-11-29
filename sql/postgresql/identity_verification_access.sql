-- OPTIONAL, SEPARATELY APPROVED ADMIN PROVISIONING after migration 0016.
-- Strictly read-only Research/Agent visibility of identity verification history and review state.
-- research_discovered_boards already exposes the derived identity state to roles that can read it.
-- Never run automatically. Grants no write access to attempts, reviews or decisions.
\set ON_ERROR_STOP on
BEGIN;
GRANT SELECT ON jobwatch.research_identity_attempts, jobwatch.board_identity_reviews
  TO jobwatch_agent_readonly, jobwatch_agent_owner;
COMMIT;
