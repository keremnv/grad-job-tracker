-- M2: activate only the opt-in HTTP acquisition writer; no scheduler/agent grants.
SET LOCAL search_path = jobwatch, pg_catalog;
GRANT INSERT ON resources, acquisition_plans, acquisition_runs, fetch_attempts,
  payloads, captured_representations, coverage_assessments, coverage_evidence_attempts,
  coverage_evidence_captures, listing_observations, document_versions,
  listing_version_documents TO jobwatch_collector;
GRANT UPDATE (status,publication_status,finished_at,result_recorded_at,termination_reason)
  ON acquisition_runs TO jobwatch_collector;
GRANT UPDATE (outcome,status_code,bytes_received,final_uri,response_metadata,
  dispatched_at,finished_at,result_recorded_at,failure_reason,revalidated_representation)
  ON fetch_attempts TO jobwatch_collector;
-- Only one sighting outcome per listing per registered run. Allow other windows
-- (e.g. planning-only observations) to remain independent.
CREATE UNIQUE INDEX v02_one_listing_observation_per_run
 ON listing_observations(run_ref,listing) WHERE run_ref IS NOT NULL;

-- Runtime receipts are single-transition records; immutable bodies, captures,
-- coverage and listing observations have no UPDATE/DELETE grant.
CREATE FUNCTION jobwatch.m2_terminal_acquisition_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF OLD.status <> 'running' OR OLD.publication_status <> 'pending'
     OR NEW.status NOT IN ('completed','failed','cancelled')
     OR NEW.publication_status NOT IN ('published','failed','superseded','not_published')
  THEN RAISE EXCEPTION 'acquisition receipt is not a pending-to-terminal transition' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER m2_terminal_acquisition_guard BEFORE UPDATE ON acquisition_runs
 FOR EACH ROW EXECUTE FUNCTION jobwatch.m2_terminal_acquisition_guard();
REVOKE ALL ON FUNCTION jobwatch.m2_terminal_acquisition_guard() FROM PUBLIC;

CREATE FUNCTION jobwatch.m2_terminal_attempt_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF OLD.outcome <> 'reserved' OR NEW.outcome NOT IN ('response','aborted','transport_failure','unknown')
     OR NEW.finished_at IS NULL OR NEW.result_recorded_at IS NULL
  THEN RAISE EXCEPTION 'fetch receipt is not a reserved-to-terminal transition' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER m2_terminal_attempt_guard BEFORE UPDATE ON fetch_attempts
 FOR EACH ROW EXECUTE FUNCTION jobwatch.m2_terminal_attempt_guard();
REVOKE ALL ON FUNCTION jobwatch.m2_terminal_attempt_guard() FROM PUBLIC;
