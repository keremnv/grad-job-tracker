-- Optional post-qualification public-evidence read scope. Run as administrator
-- ONLY after explicit approval of M5 exposure; no provisioning/role changes.
-- Both existing read roles must already exist. No table privileges or writes.
BEGIN;
GRANT SELECT ON jobwatch.research_version_history,jobwatch.research_listing_analysis,
  jobwatch.research_analysis_envelopes,jobwatch.research_listing_claims,
  jobwatch.research_claim_support,jobwatch.research_claim_supersessions,
  jobwatch.research_listing_observations,jobwatch.research_analysis_failures
  TO jobwatch_chat_readonly,jobwatch_agent_readonly;
COMMIT;
