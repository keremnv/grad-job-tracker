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
-- The kinds the agent may read. Start with work authorisation. Sponsorship needs grant-sponsorship.sql.
-- Every other stored reading stays unavailable to the agent.
CREATE VIEW jobwatch.research_pilot_kinds AS
SELECT unnest(ARRAY['work_authorisation']) AS kind;

CREATE VIEW jobwatch.research_pilot_claims AS
SELECT c.*, p.last_seen_at
FROM jobwatch.research_condition_claims c
JOIN jobwatch.postings p ON p.posting_key = c.posting_key
WHERE c.kind::text IN (SELECT kind FROM jobwatch.research_pilot_kinds);

CREATE VIEW jobwatch.research_pilot_support AS
SELECT s.* FROM jobwatch.research_condition_support s
JOIN jobwatch.condition_claims c ON c.assertion = s.assertion_id
WHERE c.kind::text IN (SELECT kind FROM jobwatch.research_pilot_kinds);

-- Name the withheld kinds instead of dropping them: a missing row would read as no requirement.
-- last_seen_at shows when collection last confirmed the listing. 'listed' alone can be weeks old.
CREATE VIEW jobwatch.research_pilot_state AS
SELECT s.version_id, s.posting_key, s.provider, s.company, s.title, s.origin, s.evidence_time,
    s.is_current_version, s.posting_status, p.last_seen_at, s.kind,
    CASE WHEN q.qualified THEN s.state ELSE 'not_qualified' END AS state,
    CASE WHEN q.qualified THEN s.stated_values END AS stated_values,
    CASE WHEN q.qualified THEN s.statements END AS statements,
    CASE WHEN q.qualified THEN s.open_mentions END AS open_mentions,
    s.executed_at, s.transformation_revision
FROM jobwatch.research_condition_state s
JOIN jobwatch.postings p ON p.posting_key = s.posting_key
CROSS JOIN LATERAL (SELECT s.kind IN (SELECT kind FROM jobwatch.research_pilot_kinds) AS qualified) q;
COMMENT ON VIEW jobwatch.research_pilot_state IS
  'not_qualified: this kind is outside the pilot, read the advert. no_statement_found is never a refusal or a permission.';

-- research_pilot_kinds has no grants, so leave its default privileges alone. A redundant REVOKE stores an
-- explicit ACL that pg_dump omits, and exact backup verification then fails.
REVOKE ALL ON jobwatch.research_condition_lineage, jobwatch.research_pilot_claims,
  jobwatch.research_pilot_support, jobwatch.research_pilot_state FROM PUBLIC;
GRANT SELECT ON jobwatch.research_condition_lineage, jobwatch.research_condition_analysis,
  jobwatch.research_pilot_claims, jobwatch.research_pilot_support, jobwatch.research_pilot_state
  TO jobwatch_agent_readonly;
COMMIT;
