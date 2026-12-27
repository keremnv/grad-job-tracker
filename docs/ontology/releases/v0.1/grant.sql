-- v0.1 proposal for the Research MCP role only. Optional after 0024 and separate owner approval. Execute as the view owner.
BEGIN;
-- Refuse a partial rollout or a lookalike schema.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM jobwatch.schema_migrations
                 WHERE version=24 AND filename='0024_condition_claims_v06.sql'
                   AND sha256='5a1743f2eab51f060c73745a5262484832c44a81f2d068355e6d5bf6d0d7f990') THEN
    RAISE EXCEPTION 'Expected the reviewed migration 0024';
  END IF;
END $$;
GRANT SELECT ON jobwatch.research_condition_analysis, jobwatch.research_condition_claims,
  jobwatch.research_condition_support, jobwatch.research_condition_state
  TO jobwatch_agent_readonly;
COMMIT;
