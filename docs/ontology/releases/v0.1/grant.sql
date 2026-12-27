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
-- Expose only the evidence class and member pointer, never the full input manifest.
CREATE VIEW jobwatch.research_condition_lineage AS
SELECT c.artifact_id, c.version_id,
    CASE WHEN p.input_manifest->'source_document'->>'capture' IS NOT NULL THEN 'qualified_capture_member'
         WHEN p.input_manifest->'source_document'->>'evidence_origin' IS NOT NULL THEN 'retained_record_only'
         ELSE 'unverified_lineage' END AS evidence_basis,
    p.input_manifest->'source_document'->>'capture' AS capture_id,
    p.input_manifest->'source_document'->>'member_path' AS member_path
FROM jobwatch.research_condition_analysis c
JOIN jobwatch.analysis_artifacts a ON a.artifact_id = c.artifact_id
JOIN jobwatch.analysis_artifacts p ON p.artifact_id = a.input_manifest->'projection'->>'artifact'
    AND p.listing_version = c.version_id;
REVOKE ALL ON jobwatch.research_condition_lineage FROM PUBLIC;
GRANT SELECT ON jobwatch.research_condition_lineage,
  jobwatch.research_condition_analysis, jobwatch.research_condition_claims,
  jobwatch.research_condition_support, jobwatch.research_condition_state
  TO jobwatch_agent_readonly;
COMMIT;
