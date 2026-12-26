SET LOCAL search_path=jobwatch,pg_catalog;

-- M4 v0.4: widen M3's computation scope without a second artifact store.
-- Pair comparisons are symmetric: canonical lower UUID first, explicit right.
ALTER TABLE analysis_artifacts ADD COLUMN comparison_version uuid REFERENCES posting_versions(id);
ALTER TABLE analysis_artifacts ADD CHECK (comparison_version IS NULL OR listing_version < comparison_version);
CREATE INDEX analysis_artifacts_comparison ON analysis_artifacts(comparison_version) WHERE comparison_version IS NOT NULL;
ALTER TABLE analysis_failures ADD COLUMN comparison_version uuid REFERENCES posting_versions(id);
ALTER TABLE analysis_failures ADD CHECK (comparison_version IS NULL OR listing_version < comparison_version);

-- Frozen candidate generation scope, *including* nonselected records.
CREATE TABLE analysis_artifact_population (
  artifact_id text NOT NULL REFERENCES analysis_artifacts(artifact_id),
  population_version uuid NOT NULL REFERENCES posting_versions(id),
  PRIMARY KEY(artifact_id,population_version)
);
CREATE INDEX analysis_artifact_population_version ON analysis_artifact_population(population_version);
REVOKE ALL ON analysis_artifact_population FROM PUBLIC,jobwatch_owner,jobwatch_collector;
GRANT SELECT ON analysis_artifact_population TO jobwatch_owner,jobwatch_collector;
GRANT INSERT ON analysis_artifact_population TO jobwatch_collector;
-- No new remote access, identity claim authority or UPDATE/DELETE.
