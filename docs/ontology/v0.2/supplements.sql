-- v0.2 reviewed PostgreSQL additions. Empty disposable schema ONLY.
-- S01: offset-aware timestamps. Adapter must parse source instants with explicit offsets.
ALTER TABLE "Execution" ALTER executed_at TYPE timestamptz;
ALTER TABLE "Observation" ALTER observed_at TYPE timestamptz, ALTER recorded_at TYPE timestamptz;
ALTER TABLE "Assertion" ALTER recorded_at TYPE timestamptz, ALTER effective_from TYPE timestamptz, ALTER effective_until TYPE timestamptz;
ALTER TABLE "TimingClaim" ALTER instant TYPE timestamptz;
ALTER TABLE "AcquisitionDecision" ALTER decided_at TYPE timestamptz, ALTER recorded_at TYPE timestamptz, ALTER scheduled_for TYPE timestamptz;
ALTER TABLE "AcquisitionRun" ALTER registered_at TYPE timestamptz, ALTER started_at TYPE timestamptz, ALTER finished_at TYPE timestamptz, ALTER result_recorded_at TYPE timestamptz;
ALTER TABLE "FetchAttempt" ALTER reserved_at TYPE timestamptz, ALTER dispatched_at TYPE timestamptz, ALTER finished_at TYPE timestamptz, ALTER result_recorded_at TYPE timestamptz;
ALTER TABLE "CapturedRepresentation" ALTER captured_at TYPE timestamptz, ALTER recorded_at TYPE timestamptz;
ALTER TABLE "CoverageAssessment" ALTER assessed_at TYPE timestamptz, ALTER recorded_at TYPE timestamptz;
ALTER TABLE "DiscoveryOutcome" ALTER recorded_at TYPE timestamptz;
-- S02: existing one-to-one assertion details (inverse uniqueness omitted by generator).
ALTER TABLE "IdentityClaim" ADD UNIQUE (assertion);
ALTER TABLE "ProgrammeMembershipClaim" ADD UNIQUE (assertion);
ALTER TABLE "RoleClaim" ADD UNIQUE (assertion);
ALTER TABLE "QualificationClaim" ADD UNIQUE (assertion);
ALTER TABLE "ConditionClaim" ADD UNIQUE (assertion);
ALTER TABLE "LocationClaim" ADD UNIQUE (assertion);
ALTER TABLE "TimingClaim" ADD UNIQUE (assertion);
ALTER TABLE "CompensationClaim" ADD UNIQUE (assertion);
-- S03–S05: preserve C1 checks and widen assertion subjects.
ALTER TABLE "IdentityClaim" ADD CHECK (num_nonnulls(employer, opportunity, programme) = 1);
ALTER TABLE "Assertion" ALTER record_order TYPE bigint, ADD UNIQUE (record_order),
  ADD CHECK (num_nonnulls(about, about_employer, about_programme, about_opportunity)=1),
  ADD CHECK (effective_from IS NULL OR effective_until IS NULL OR effective_from<=effective_until);
ALTER TABLE "TimingClaim" ADD CHECK (earliest IS NULL OR latest IS NULL OR earliest<=latest);
ALTER TABLE "ListingVersion" ADD UNIQUE (listing_version_id, listing);
ALTER TABLE "CoverageAssessment" ADD UNIQUE (coverage_assessment_id, run);
ALTER TABLE "Observation"
  ADD CHECK ((outcome='seen') = (seen_version IS NOT NULL)),
  ADD CHECK (coverage_ref IS NULL OR run_ref IS NOT NULL),
  ADD CHECK (outcome <> 'absent_in_scope' OR (run_ref IS NOT NULL AND coverage_ref IS NOT NULL AND observed_at IS NOT NULL)),
  ADD FOREIGN KEY (seen_version, listing) REFERENCES "ListingVersion"(listing_version_id, listing),
  ADD FOREIGN KEY (coverage_ref, run_ref) REFERENCES "CoverageAssessment"(coverage_assessment_id, run);
-- S06: physical content-addressed storage, explicit outside logical model.
ALTER TABLE "Payload" ALTER byte_length TYPE bigint,
  ADD COLUMN stored_bytes bytea NOT NULL,
  ADD CHECK (byte_length >= 0 AND byte_length=octet_length(stored_bytes)
             AND sha256=encode(pg_catalog.sha256(stored_bytes),'hex'));
-- S07: typed references and local acquisition shapes.
ALTER TABLE "AcquisitionPlan" ALTER byte_limit TYPE bigint, ALTER time_limit_ms TYPE bigint,
  ADD UNIQUE (plan_key, revision),
  ADD CHECK (num_nonnulls(source,resource,employer)=1),
  ADD CHECK (mode <> 'enumeration' OR source IS NOT NULL),
  ADD CHECK (mode <> 'monitoring' OR resource IS NOT NULL),
  ADD CHECK (cadence_seconds>0 AND peak_cadence_seconds>0),
  ADD CHECK (request_limit>0 AND byte_limit>0 AND time_limit_ms>0),
  ADD CHECK (decision_budget_usd>=0);
ALTER TABLE "AcquisitionDecision" ALTER remaining_bytes TYPE bigint,
  ADD CHECK (recorded_at>=decided_at),
  ADD CHECK (remaining_requests>=0 AND remaining_bytes>=0),
  ADD CHECK (selection_probability BETWEEN 0 AND 1),
  ADD CHECK ((kind='schedule' AND within_run IS NULL AND chosen_link IS NULL)
      OR (kind='link_selection' AND within_run IS NOT NULL
          AND (outcome<>'selected' OR chosen_link IS NOT NULL)));
ALTER TABLE "AcquisitionRun" ALTER run_order TYPE bigint,
  ADD CHECK (publication_status<>'published' OR status='completed'),
  ADD CHECK (status NOT IN ('completed','failed','cancelled') OR
             (finished_at IS NOT NULL AND result_recorded_at IS NOT NULL AND termination_reason IS NOT NULL)),
  ADD CHECK (started_at IS NULL OR started_at>=registered_at),
  ADD CHECK (finished_at IS NULL OR finished_at>=COALESCE(started_at,registered_at)),
  ADD CHECK (result_recorded_at IS NULL OR result_recorded_at>=COALESCE(finished_at,registered_at));
ALTER TABLE "FetchAttempt" ALTER bytes_received TYPE bigint,
  ADD CHECK (bytes_received>=0),
  ADD CHECK (status_code BETWEEN 100 AND 599),
  ADD CHECK (outcome<>'response' OR (status_code IS NOT NULL AND dispatched_at IS NOT NULL)),
  ADD CHECK (dispatched_at IS NULL OR dispatched_at>=reserved_at),
  ADD CHECK (finished_at IS NULL OR finished_at>=COALESCE(dispatched_at,reserved_at)),
  ADD CHECK (result_recorded_at IS NULL OR result_recorded_at>=COALESCE(finished_at,reserved_at)),
  ADD CHECK ((parent_attempt IS NULL)=(parent_relation IS NULL)),
  ADD CHECK (revalidated_representation IS NULL OR
              (outcome='response' AND status_code IS NOT DISTINCT FROM 304 AND variant_key IS NOT NULL));
ALTER TABLE "CapturedRepresentation"
  ADD CHECK (recorded_at>=captured_at),
  ADD CHECK ((kind='http_body' AND origin_attempt IS NOT NULL)
             OR (kind='rendered_dom' AND produced_by IS NOT NULL));
CREATE UNIQUE INDEX "v02_one_http_body_per_attempt" ON "CapturedRepresentation"(origin_attempt)
 WHERE kind='http_body';
ALTER TABLE "CoverageAssessment"
  ADD CHECK (recorded_at>=assessed_at),
  ADD CHECK (NOT absence_safe OR
             (source IS NOT NULL AND capture_validity='valid' AND enumeration='complete_under_contract')),
  ADD CHECK (expected_members>=0 AND enumerated_members>=0 AND captured_members>=0
             AND valid_members>=0 AND skipped_members>=0 AND failed_members>=0);
ALTER TABLE "LinkOccurrence" ADD CHECK (ordinal>=0), ADD UNIQUE(document,ordinal);
ALTER TABLE "EvidenceLocator" ADD CHECK (block_ordinal>=0),
  ADD CHECK ((start_offset IS NULL)=(end_offset IS NULL)),
  ADD CHECK (start_offset IS NULL OR (start_offset>=0 AND end_offset>start_offset AND offset_unit IS NOT NULL));
ALTER TABLE "DiscoveryOutcome" ADD CHECK (kind<>'verified_source' OR source IS NOT NULL),
  ADD CHECK (kind<>'listing_discovered' OR listing IS NOT NULL);
-- Cross-table publication/revision/capture semantics use the audit in findings.sql.
-- Physical immutability, transaction ordering, privileges and scoped validation are
-- supplied by existing production publication adapters during integration, not this DDL.
