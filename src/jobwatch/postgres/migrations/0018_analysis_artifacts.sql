SET LOCAL search_path = jobwatch, pg_catalog;

-- AnalysisArtifact and AnalysisFailure in the packaged Ossie v0.3 model.
-- JSONB preserves the versioned direct-input envelope; output is canonical JSON
-- bytes in the existing content-addressed Payload table.
CREATE TABLE analysis_artifacts (
  artifact_id text PRIMARY KEY,
  execution text NOT NULL UNIQUE REFERENCES transformation_executions(execution_id),
  listing_version uuid NOT NULL REFERENCES posting_versions(id),
  input_manifest jsonb NOT NULL CHECK (jsonb_typeof(input_manifest)='object'),
  output text NOT NULL REFERENCES payloads(sha256),
  CHECK (artifact_id=execution AND artifact_id ~ '^[0-9a-f]{64}$')
);
CREATE INDEX analysis_artifacts_listing ON analysis_artifacts(listing_version);
-- The named dependency manifest also has a relational, FK-backed edge set.
CREATE TABLE analysis_artifact_inputs (
  artifact_id text NOT NULL REFERENCES analysis_artifacts(artifact_id),
  upstream_artifact text NOT NULL REFERENCES analysis_artifacts(artifact_id),
  PRIMARY KEY (artifact_id,upstream_artifact),
  CHECK (artifact_id<>upstream_artifact)
);
CREATE INDEX analysis_artifact_inputs_upstream ON analysis_artifact_inputs(upstream_artifact);
CREATE TABLE analysis_failures (
  failure_id text PRIMARY KEY,
  listing_version uuid NOT NULL REFERENCES posting_versions(id),
  node text NOT NULL,
  input_fingerprint text NOT NULL CHECK (input_fingerprint ~ '^[0-9a-f]{64}$'),
  reason text NOT NULL,
  recorded_at timestamptz NOT NULL
);
CREATE INDEX analysis_failures_listing ON analysis_failures(listing_version,recorded_at);
REVOKE ALL ON analysis_artifacts, analysis_artifact_inputs, analysis_failures FROM PUBLIC,jobwatch_owner,jobwatch_collector;
GRANT SELECT ON analysis_artifacts, analysis_artifact_inputs, analysis_failures TO jobwatch_owner,jobwatch_collector;
GRANT INSERT ON analysis_artifacts, analysis_artifact_inputs, analysis_failures, transformations, transformation_executions,
  execution_input_documents, execution_input_captures, execution_reference_versions, document_derivations,
  evidence_locators, assertions, qualification_claims, timing_claims, assertion_support
  TO jobwatch_collector;
-- M2 already grants INSERT on document_versions, listing_version_documents and payloads.
-- No UPDATE/DELETE, no agent access, no owner authority, no scheduling changes.
