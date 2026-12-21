-- 0016: ontology v0.2 physical foundation, additive and inactive.
-- Reviewed projection of docs/ontology/v0.2/schema.generated.sql + supplements.sql.
-- Existing tables, privileges, publishers, scheduling and owner workflows remain authoritative.
-- Do not apply to production before integrated deployment qualification.
SET LOCAL search_path = jobwatch, pg_catalog;


CREATE TYPE ontology_visibility AS ENUM ('seen', 'absent_in_scope', 'inadequate_coverage', 'unchecked');

CREATE TYPE ontology_evidence_basis AS ENUM ('source_statement', 'system_interpretation', 'human_correction');

CREATE TYPE ontology_resolution AS ENUM ('candidate', 'accepted', 'disputed', 'rejected');

CREATE TYPE ontology_role_kind AS ENUM ('graduate_scheme', 'graduate_role', 'entry_level', 'internship', 'placement', 'expression_of_interest', 'other');

CREATE TYPE ontology_timing_kind AS ENUM ('published', 'opens', 'closes', 'valid_through', 'employment_start', 'graduation_window', 'intake', 'rolling', 'no_fixed_deadline', 'early_close_may_apply', 'applications_open', 'applications_closed');

CREATE TYPE ontology_place_role AS ENUM ('offered', 'possible_placement', 'remote_residency', 'office_mention');

CREATE TYPE ontology_modality AS ENUM ('required', 'preferred', 'accepted', 'explicitly_waived', 'unresolved');

CREATE TYPE ontology_pay_component AS ENUM ('base', 'bonus', 'equity', 'allowance', 'other');

CREATE TYPE ontology_condition_kind AS ENUM ('experience', 'sponsorship', 'work_authorisation', 'citizenship', 'clearance', 'application_step', 'employment_type', 'programme_duration');

CREATE TYPE ontology_acquisition_mode AS ENUM ('enumeration', 'monitoring', 'exploration');

CREATE TYPE ontology_acquisition_decision_kind AS ENUM ('schedule', 'link_selection');

CREATE TYPE ontology_acquisition_decision_outcome AS ENUM ('selected', 'deferred', 'skipped');

CREATE TYPE ontology_acquisition_run_status AS ENUM ('registered', 'running', 'completed', 'failed', 'cancelled', 'unknown');

CREATE TYPE ontology_publication_status AS ENUM ('pending', 'published', 'not_published', 'failed', 'superseded', 'not_applicable', 'unknown');

CREATE TYPE ontology_fetch_outcome AS ENUM ('reserved', 'response', 'transport_failure', 'aborted', 'unknown');

CREATE TYPE ontology_capture_kind AS ENUM ('http_body', 'rendered_dom');

CREATE TYPE ontology_capture_completeness AS ENUM ('complete', 'partial');

CREATE TYPE ontology_capture_validity AS ENUM ('valid', 'partial', 'invalid', 'unavailable', 'not_checked');

CREATE TYPE ontology_enumeration_status AS ENUM ('complete_under_contract', 'incomplete', 'unverified', 'not_applicable');

CREATE TYPE ontology_discovery_kind AS ENUM ('recruitment_hub', 'candidate_source', 'verified_source', 'listing_discovered');

CREATE TABLE document_versions (
	document_version_id TEXT NOT NULL,
	content_digest TEXT NOT NULL,
	representation TEXT NOT NULL,
	origin_capture TEXT,
	payload TEXT,
	produced_by TEXT,
	PRIMARY KEY (document_version_id)
);

CREATE TABLE recruitment_programmes (
	recruitment_programme_id TEXT NOT NULL,
	programme_name TEXT NOT NULL,
	PRIMARY KEY (recruitment_programme_id)
);

CREATE TABLE recruitment_opportunities (
	recruitment_opportunity_id TEXT NOT NULL,
	label TEXT,
	PRIMARY KEY (recruitment_opportunity_id)
);

CREATE TABLE evidence_locators (
	evidence_locator_id TEXT NOT NULL,
	document TEXT NOT NULL,
	field_path TEXT,
	exact_quote TEXT,
	start_offset INTEGER,
	end_offset INTEGER,
	offset_unit TEXT,
	block_ordinal INTEGER,
	path_scheme TEXT,
	source_locator TEXT,
	PRIMARY KEY (evidence_locator_id)
);

CREATE TABLE transformations (
	transformation_id TEXT NOT NULL,
	definition_key TEXT NOT NULL,
	revision TEXT NOT NULL,
	PRIMARY KEY (transformation_id)
);

CREATE TABLE resources (
	resource_id TEXT NOT NULL,
	uri TEXT NOT NULL,
	resource_kind TEXT,
	PRIMARY KEY (resource_id)
);

CREATE TABLE acquisition_decisions (
	acquisition_decision_id TEXT NOT NULL,
	plan TEXT NOT NULL,
	kind ontology_acquisition_decision_kind NOT NULL,
	outcome ontology_acquisition_decision_outcome NOT NULL,
	within_run TEXT,
	chosen_link TEXT,
	eligible_candidates_ref TEXT,
	reason TEXT NOT NULL,
	policy_parameters TEXT,
	remaining_requests INTEGER,
	remaining_bytes INTEGER,
	selection_probability NUMERIC,
	decided_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	recorded_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	scheduled_for TIMESTAMP WITHOUT TIME ZONE,
	PRIMARY KEY (acquisition_decision_id)
);

CREATE TABLE acquisition_runs (
	acquisition_run_id TEXT NOT NULL,
	plan TEXT NOT NULL,
	scheduled_by TEXT,
	scope_key TEXT NOT NULL,
	scope_definition TEXT NOT NULL,
	run_order INTEGER,
	status ontology_acquisition_run_status NOT NULL,
	publication_status ontology_publication_status NOT NULL,
	registered_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	started_at TIMESTAMP WITHOUT TIME ZONE,
	finished_at TIMESTAMP WITHOUT TIME ZONE,
	result_recorded_at TIMESTAMP WITHOUT TIME ZONE,
	termination_reason TEXT,
	PRIMARY KEY (acquisition_run_id)
);

CREATE TABLE fetch_attempts (
	fetch_attempt_id TEXT NOT NULL,
	run TEXT NOT NULL,
	resource TEXT NOT NULL,
	decision TEXT,
	parent_attempt TEXT,
	parent_relation TEXT,
	purpose TEXT NOT NULL,
	method TEXT NOT NULL,
	requested_uri TEXT NOT NULL,
	final_uri TEXT,
	request_metadata TEXT,
	response_metadata TEXT,
	variant_key TEXT,
	outcome ontology_fetch_outcome NOT NULL,
	status_code INTEGER,
	bytes_received INTEGER,
	reserved_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	dispatched_at TIMESTAMP WITHOUT TIME ZONE,
	finished_at TIMESTAMP WITHOUT TIME ZONE,
	result_recorded_at TIMESTAMP WITHOUT TIME ZONE,
	failure_reason TEXT,
	revalidated_representation TEXT,
	PRIMARY KEY (fetch_attempt_id)
);

CREATE TABLE payloads (
	sha256 TEXT NOT NULL,
	byte_length INTEGER NOT NULL,
	PRIMARY KEY (sha256)
);

CREATE TABLE captured_representations (
	captured_representation_id TEXT NOT NULL,
	run TEXT NOT NULL,
	resource TEXT NOT NULL,
	origin_attempt TEXT,
	payload TEXT NOT NULL,
	kind ontology_capture_kind NOT NULL,
	completeness ontology_capture_completeness NOT NULL,
	media_type TEXT,
	charset TEXT,
	content_encoding TEXT,
	variant_key TEXT,
	etag TEXT,
	last_modified TEXT,
	capture_metadata TEXT,
	produced_by TEXT,
	captured_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	recorded_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (captured_representation_id)
);

CREATE TABLE link_occurrences (
	link_occurrence_id TEXT NOT NULL,
	document TEXT NOT NULL,
	locator TEXT NOT NULL,
	destination TEXT NOT NULL,
	href TEXT NOT NULL,
	anchor_text TEXT,
	ordinal INTEGER NOT NULL,
	PRIMARY KEY (link_occurrence_id)
);

CREATE TABLE transformation_executions (
	execution_id TEXT NOT NULL,
	operation TEXT NOT NULL,
	executed_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (execution_id),
	FOREIGN KEY(operation) REFERENCES transformations (transformation_id)
);

CREATE TABLE document_derivations (
	document_version_id TEXT,
	derived_from_document_version_id TEXT,
	PRIMARY KEY (document_version_id, derived_from_document_version_id),
	FOREIGN KEY(document_version_id) REFERENCES document_versions (document_version_id),
	FOREIGN KEY(derived_from_document_version_id) REFERENCES document_versions (document_version_id)
);

CREATE TABLE acquisition_plans (
	acquisition_plan_id TEXT NOT NULL,
	plan_key TEXT NOT NULL,
	revision TEXT NOT NULL,
	mode ontology_acquisition_mode NOT NULL,
	source bigint,
	resource TEXT,
	employer bigint,
	scope_key TEXT NOT NULL,
	scope_definition TEXT NOT NULL,
	contract_revision TEXT NOT NULL,
	schedule_spec TEXT,
	cadence_seconds INTEGER,
	peak_cadence_seconds INTEGER,
	request_limit INTEGER,
	byte_limit INTEGER,
	time_limit_ms INTEGER,
	decision_budget_usd NUMERIC,
	PRIMARY KEY (acquisition_plan_id),
	FOREIGN KEY(source) REFERENCES sources (id),
	FOREIGN KEY(resource) REFERENCES resources (resource_id),
	FOREIGN KEY(employer) REFERENCES employers (id)
);

CREATE TABLE coverage_assessments (
	coverage_assessment_id TEXT NOT NULL,
	run TEXT NOT NULL,
	source bigint,
	scope_key TEXT NOT NULL,
	scope_definition TEXT NOT NULL,
	contract_revision TEXT NOT NULL,
	capture_validity ontology_capture_validity NOT NULL,
	enumeration ontology_enumeration_status NOT NULL,
	absence_safe BOOLEAN NOT NULL,
	expected_members INTEGER,
	enumerated_members INTEGER,
	captured_members INTEGER,
	valid_members INTEGER,
	skipped_members INTEGER,
	failed_members INTEGER,
	provider_details TEXT,
	basis TEXT NOT NULL,
	supersedes TEXT,
	assessed_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	recorded_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (coverage_assessment_id),
	FOREIGN KEY(run) REFERENCES acquisition_runs (acquisition_run_id),
	FOREIGN KEY(source) REFERENCES sources (id),
	FOREIGN KEY(supersedes) REFERENCES coverage_assessments (coverage_assessment_id)
);

CREATE TABLE execution_input_documents (
	execution_id TEXT,
	input_documents_document_version_id TEXT,
	PRIMARY KEY (execution_id, input_documents_document_version_id),
	FOREIGN KEY(execution_id) REFERENCES transformation_executions (execution_id),
	FOREIGN KEY(input_documents_document_version_id) REFERENCES document_versions (document_version_id)
);

CREATE TABLE execution_reference_versions (
	execution_id TEXT,
	reference_versions TEXT,
	PRIMARY KEY (execution_id, reference_versions),
	FOREIGN KEY(execution_id) REFERENCES transformation_executions (execution_id)
);

CREATE TABLE execution_input_captures (
	execution_id TEXT,
	input_captures_captured_representation_id TEXT,
	PRIMARY KEY (execution_id, input_captures_captured_representation_id),
	FOREIGN KEY(execution_id) REFERENCES transformation_executions (execution_id),
	FOREIGN KEY(input_captures_captured_representation_id) REFERENCES captured_representations (captured_representation_id)
);

CREATE TABLE discovery_outcomes (
	discovery_outcome_id TEXT NOT NULL,
	run TEXT NOT NULL,
	resource TEXT NOT NULL,
	decision TEXT,
	kind ontology_discovery_kind NOT NULL,
	status ontology_resolution NOT NULL,
	source bigint,
	listing text,
	opportunity TEXT,
	produced_by TEXT NOT NULL,
	supersedes TEXT,
	recorded_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (discovery_outcome_id),
	FOREIGN KEY(run) REFERENCES acquisition_runs (acquisition_run_id),
	FOREIGN KEY(resource) REFERENCES resources (resource_id),
	FOREIGN KEY(decision) REFERENCES acquisition_decisions (acquisition_decision_id),
	FOREIGN KEY(source) REFERENCES sources (id),
	FOREIGN KEY(listing) REFERENCES postings (posting_key),
	FOREIGN KEY(opportunity) REFERENCES recruitment_opportunities (recruitment_opportunity_id),
	FOREIGN KEY(produced_by) REFERENCES transformation_executions (execution_id),
	FOREIGN KEY(supersedes) REFERENCES discovery_outcomes (discovery_outcome_id)
);

CREATE TABLE coverage_evidence_captures (
	coverage_assessment_id TEXT,
	evidence_captures_captured_representation_id TEXT,
	PRIMARY KEY (coverage_assessment_id, evidence_captures_captured_representation_id),
	FOREIGN KEY(coverage_assessment_id) REFERENCES coverage_assessments (coverage_assessment_id),
	FOREIGN KEY(evidence_captures_captured_representation_id) REFERENCES captured_representations (captured_representation_id)
);

CREATE TABLE coverage_evidence_attempts (
	coverage_assessment_id TEXT,
	evidence_attempts_fetch_attempt_id TEXT,
	PRIMARY KEY (coverage_assessment_id, evidence_attempts_fetch_attempt_id),
	FOREIGN KEY(coverage_assessment_id) REFERENCES coverage_assessments (coverage_assessment_id),
	FOREIGN KEY(evidence_attempts_fetch_attempt_id) REFERENCES fetch_attempts (fetch_attempt_id)
);

CREATE TABLE listing_observations (
	observation_id TEXT NOT NULL,
	listing text NOT NULL,
	window_ref TEXT NOT NULL,
	run_ref TEXT,
	outcome ontology_visibility NOT NULL,
	coverage_ref TEXT,
	seen_version uuid,
	observed_at TIMESTAMP WITHOUT TIME ZONE,
	recorded_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (observation_id),
	FOREIGN KEY(listing) REFERENCES postings (posting_key),
	FOREIGN KEY(run_ref) REFERENCES acquisition_runs (acquisition_run_id),
	FOREIGN KEY(coverage_ref) REFERENCES coverage_assessments (coverage_assessment_id),
	FOREIGN KEY(seen_version) REFERENCES posting_versions (id)
);

CREATE TABLE assertions (
	assertion_id TEXT NOT NULL,
	about uuid,
	basis ontology_evidence_basis NOT NULL,
	produced_by TEXT NOT NULL,
	recorded_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	effective_from TIMESTAMP WITHOUT TIME ZONE,
	effective_until TIMESTAMP WITHOUT TIME ZONE,
	record_order INTEGER NOT NULL,
	scope_text TEXT,
	revision_reason TEXT,
	about_employer bigint,
	about_programme TEXT,
	about_opportunity TEXT,
	PRIMARY KEY (assertion_id),
	FOREIGN KEY(about) REFERENCES posting_versions (id),
	FOREIGN KEY(produced_by) REFERENCES transformation_executions (execution_id),
	FOREIGN KEY(about_employer) REFERENCES employers (id),
	FOREIGN KEY(about_programme) REFERENCES recruitment_programmes (recruitment_programme_id),
	FOREIGN KEY(about_opportunity) REFERENCES recruitment_opportunities (recruitment_opportunity_id)
);

CREATE TABLE listing_version_documents (
	listing_version_id uuid,
	documents_document_version_id TEXT,
	PRIMARY KEY (listing_version_id, documents_document_version_id),
	FOREIGN KEY(listing_version_id) REFERENCES posting_versions (id),
	FOREIGN KEY(documents_document_version_id) REFERENCES document_versions (document_version_id)
);

CREATE TABLE discovery_outcome_support (
	discovery_outcome_id TEXT,
	support_evidence_locator_id TEXT,
	PRIMARY KEY (discovery_outcome_id, support_evidence_locator_id),
	FOREIGN KEY(discovery_outcome_id) REFERENCES discovery_outcomes (discovery_outcome_id),
	FOREIGN KEY(support_evidence_locator_id) REFERENCES evidence_locators (evidence_locator_id)
);

CREATE TABLE identity_claims (
	identity_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	status ontology_resolution NOT NULL,
	employer bigint,
	opportunity TEXT,
	programme TEXT,
	PRIMARY KEY (identity_claim_id),
	FOREIGN KEY(assertion) REFERENCES assertions (assertion_id),
	FOREIGN KEY(employer) REFERENCES employers (id),
	FOREIGN KEY(opportunity) REFERENCES recruitment_opportunities (recruitment_opportunity_id),
	FOREIGN KEY(programme) REFERENCES recruitment_programmes (recruitment_programme_id)
);

CREATE TABLE programme_membership_claims (
	programme_membership_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	status ontology_resolution NOT NULL,
	opportunity TEXT NOT NULL,
	programme TEXT NOT NULL,
	PRIMARY KEY (programme_membership_claim_id),
	FOREIGN KEY(assertion) REFERENCES assertions (assertion_id),
	FOREIGN KEY(opportunity) REFERENCES recruitment_opportunities (recruitment_opportunity_id),
	FOREIGN KEY(programme) REFERENCES recruitment_programmes (recruitment_programme_id)
);

CREATE TABLE role_claims (
	role_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	kind ontology_role_kind NOT NULL,
	occupation_uri TEXT,
	PRIMARY KEY (role_claim_id),
	FOREIGN KEY(assertion) REFERENCES assertions (assertion_id)
);

CREATE TABLE timing_claims (
	timing_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	kind ontology_timing_kind NOT NULL,
	wording TEXT NOT NULL,
	earliest DATE,
	latest DATE,
	precision_label TEXT,
	instant TIMESTAMP WITHOUT TIME ZONE,
	zone_name TEXT,
	normalised_value TEXT,
	PRIMARY KEY (timing_claim_id),
	FOREIGN KEY(assertion) REFERENCES assertions (assertion_id)
);

CREATE TABLE location_claims (
	location_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	place TEXT NOT NULL,
	role ontology_place_role NOT NULL,
	working_pattern TEXT,
	PRIMARY KEY (location_claim_id),
	FOREIGN KEY(assertion) REFERENCES assertions (assertion_id)
);

CREATE TABLE qualification_claims (
	qualification_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	modality ontology_modality NOT NULL,
	wording TEXT NOT NULL,
	degree_level TEXT,
	grade_comparator TEXT,
	classification_code TEXT,
	education_system TEXT,
	related_subjects BOOLEAN,
	enrolment_condition TEXT,
	pathway_group TEXT,
	alternative_text TEXT,
	condition_text TEXT,
	PRIMARY KEY (qualification_claim_id),
	FOREIGN KEY(assertion) REFERENCES assertions (assertion_id)
);

CREATE TABLE compensation_claims (
	compensation_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	component ontology_pay_component NOT NULL,
	wording TEXT NOT NULL,
	lower_amount NUMERIC,
	upper_amount NUMERIC,
	currency TEXT,
	period TEXT,
	PRIMARY KEY (compensation_claim_id),
	FOREIGN KEY(assertion) REFERENCES assertions (assertion_id)
);

CREATE TABLE condition_claims (
	condition_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	kind ontology_condition_kind NOT NULL,
	modality ontology_modality NOT NULL,
	wording TEXT NOT NULL,
	PRIMARY KEY (condition_claim_id),
	FOREIGN KEY(assertion) REFERENCES assertions (assertion_id)
);

CREATE TABLE assertion_support (
	assertion_id TEXT,
	support_evidence_locator_id TEXT,
	PRIMARY KEY (assertion_id, support_evidence_locator_id),
	FOREIGN KEY(assertion_id) REFERENCES assertions (assertion_id),
	FOREIGN KEY(support_evidence_locator_id) REFERENCES evidence_locators (evidence_locator_id)
);

CREATE TABLE assertion_derivations (
	assertion_id TEXT,
	derived_from_assertion_id TEXT,
	PRIMARY KEY (assertion_id, derived_from_assertion_id),
	FOREIGN KEY(assertion_id) REFERENCES assertions (assertion_id),
	FOREIGN KEY(derived_from_assertion_id) REFERENCES assertions (assertion_id)
);

CREATE TABLE assertion_supersessions (
	assertion_id TEXT,
	supersedes_assertion_id TEXT,
	PRIMARY KEY (assertion_id, supersedes_assertion_id),
	FOREIGN KEY(assertion_id) REFERENCES assertions (assertion_id),
	FOREIGN KEY(supersedes_assertion_id) REFERENCES assertions (assertion_id)
);

CREATE TABLE qualification_claim_subjects (
	qualification_claim_id TEXT,
	subjects TEXT,
	PRIMARY KEY (qualification_claim_id, subjects),
	FOREIGN KEY(qualification_claim_id) REFERENCES qualification_claims (qualification_claim_id)
);

ALTER TABLE link_occurrences ADD FOREIGN KEY(destination) REFERENCES resources (resource_id);

ALTER TABLE fetch_attempts ADD FOREIGN KEY(parent_attempt) REFERENCES fetch_attempts (fetch_attempt_id);

ALTER TABLE fetch_attempts ADD FOREIGN KEY(revalidated_representation) REFERENCES captured_representations (captured_representation_id);

ALTER TABLE link_occurrences ADD FOREIGN KEY(document) REFERENCES document_versions (document_version_id);

ALTER TABLE acquisition_decisions ADD FOREIGN KEY(plan) REFERENCES acquisition_plans (acquisition_plan_id);

ALTER TABLE acquisition_runs ADD FOREIGN KEY(plan) REFERENCES acquisition_plans (acquisition_plan_id);

ALTER TABLE evidence_locators ADD FOREIGN KEY(source_locator) REFERENCES evidence_locators (evidence_locator_id);

ALTER TABLE captured_representations ADD FOREIGN KEY(run) REFERENCES acquisition_runs (acquisition_run_id);

ALTER TABLE acquisition_decisions ADD FOREIGN KEY(within_run) REFERENCES acquisition_runs (acquisition_run_id);

ALTER TABLE captured_representations ADD FOREIGN KEY(resource) REFERENCES resources (resource_id);

ALTER TABLE document_versions ADD FOREIGN KEY(produced_by) REFERENCES transformation_executions (execution_id);

ALTER TABLE acquisition_runs ADD FOREIGN KEY(scheduled_by) REFERENCES acquisition_decisions (acquisition_decision_id);

ALTER TABLE acquisition_decisions ADD FOREIGN KEY(chosen_link) REFERENCES link_occurrences (link_occurrence_id);

ALTER TABLE fetch_attempts ADD FOREIGN KEY(run) REFERENCES acquisition_runs (acquisition_run_id);

ALTER TABLE captured_representations ADD FOREIGN KEY(origin_attempt) REFERENCES fetch_attempts (fetch_attempt_id);

ALTER TABLE captured_representations ADD FOREIGN KEY(payload) REFERENCES payloads (sha256);

ALTER TABLE document_versions ADD FOREIGN KEY(payload) REFERENCES payloads (sha256);

ALTER TABLE captured_representations ADD FOREIGN KEY(produced_by) REFERENCES transformation_executions (execution_id);

ALTER TABLE fetch_attempts ADD FOREIGN KEY(resource) REFERENCES resources (resource_id);

ALTER TABLE document_versions ADD FOREIGN KEY(origin_capture) REFERENCES captured_representations (captured_representation_id);

ALTER TABLE link_occurrences ADD FOREIGN KEY(locator) REFERENCES evidence_locators (evidence_locator_id);

ALTER TABLE evidence_locators ADD FOREIGN KEY(document) REFERENCES document_versions (document_version_id);

ALTER TABLE fetch_attempts ADD FOREIGN KEY(decision) REFERENCES acquisition_decisions (acquisition_decision_id);

CREATE INDEX ON document_derivations (derived_from_document_version_id);

CREATE INDEX ON execution_input_documents (input_documents_document_version_id);

CREATE INDEX ON execution_reference_versions (reference_versions);

CREATE INDEX ON execution_input_captures (input_captures_captured_representation_id);

CREATE INDEX ON coverage_evidence_captures (evidence_captures_captured_representation_id);

CREATE INDEX ON coverage_evidence_attempts (evidence_attempts_fetch_attempt_id);

CREATE INDEX ON listing_version_documents (documents_document_version_id);

CREATE INDEX ON discovery_outcome_support (support_evidence_locator_id);

CREATE INDEX ON assertion_support (support_evidence_locator_id);

CREATE INDEX ON assertion_derivations (derived_from_assertion_id);

CREATE INDEX ON assertion_supersessions (supersedes_assertion_id);

CREATE INDEX ON qualification_claim_subjects (subjects);

-- v0.2 reviewed PostgreSQL additions, applied exclusively to newly created tables.
-- S01: offset-aware timestamps. Adapter must parse source instants with explicit offsets.
ALTER TABLE transformation_executions ALTER executed_at TYPE timestamptz;
ALTER TABLE listing_observations ALTER observed_at TYPE timestamptz, ALTER recorded_at TYPE timestamptz;
ALTER TABLE assertions ALTER recorded_at TYPE timestamptz, ALTER effective_from TYPE timestamptz, ALTER effective_until TYPE timestamptz;
ALTER TABLE timing_claims ALTER instant TYPE timestamptz;
ALTER TABLE acquisition_decisions ALTER decided_at TYPE timestamptz, ALTER recorded_at TYPE timestamptz, ALTER scheduled_for TYPE timestamptz;
ALTER TABLE acquisition_runs ALTER registered_at TYPE timestamptz, ALTER started_at TYPE timestamptz, ALTER finished_at TYPE timestamptz, ALTER result_recorded_at TYPE timestamptz;
ALTER TABLE fetch_attempts ALTER reserved_at TYPE timestamptz, ALTER dispatched_at TYPE timestamptz, ALTER finished_at TYPE timestamptz, ALTER result_recorded_at TYPE timestamptz;
ALTER TABLE captured_representations ALTER captured_at TYPE timestamptz, ALTER recorded_at TYPE timestamptz;
ALTER TABLE coverage_assessments ALTER assessed_at TYPE timestamptz, ALTER recorded_at TYPE timestamptz;
ALTER TABLE discovery_outcomes ALTER recorded_at TYPE timestamptz;
-- S02: existing one-to-one assertion details (inverse uniqueness omitted by generator).
ALTER TABLE identity_claims ADD UNIQUE (assertion);
ALTER TABLE programme_membership_claims ADD UNIQUE (assertion);
ALTER TABLE role_claims ADD UNIQUE (assertion);
ALTER TABLE qualification_claims ADD UNIQUE (assertion);
ALTER TABLE condition_claims ADD UNIQUE (assertion);
ALTER TABLE location_claims ADD UNIQUE (assertion);
ALTER TABLE timing_claims ADD UNIQUE (assertion);
ALTER TABLE compensation_claims ADD UNIQUE (assertion);
-- S03–S05: preserve C1 checks and widen assertion subjects.
ALTER TABLE identity_claims ADD CHECK (num_nonnulls(employer, opportunity, programme) = 1);
ALTER TABLE assertions ALTER record_order TYPE bigint, ADD UNIQUE (record_order),
  ADD CHECK (num_nonnulls(about, about_employer, about_programme, about_opportunity)=1),
  ADD CHECK (effective_from IS NULL OR effective_until IS NULL OR effective_from<=effective_until);
ALTER TABLE timing_claims ADD CHECK (earliest IS NULL OR latest IS NULL OR earliest<=latest);
-- Reuse posting_versions UNIQUE(posting_key,id).
ALTER TABLE coverage_assessments ADD UNIQUE (coverage_assessment_id, run);
ALTER TABLE listing_observations
  ADD CHECK ((outcome='seen') = (seen_version IS NOT NULL)),
  ADD CHECK (coverage_ref IS NULL OR run_ref IS NOT NULL),
  ADD CHECK (outcome <> 'absent_in_scope' OR (run_ref IS NOT NULL AND coverage_ref IS NOT NULL AND observed_at IS NOT NULL)),
  ADD FOREIGN KEY (seen_version, listing) REFERENCES posting_versions(id, posting_key),
  ADD FOREIGN KEY (coverage_ref, run_ref) REFERENCES coverage_assessments(coverage_assessment_id, run);
-- S06: physical content-addressed storage, explicit outside logical model.
ALTER TABLE payloads ALTER byte_length TYPE bigint,
  ADD COLUMN stored_bytes bytea NOT NULL,
  ADD CHECK (byte_length >= 0 AND byte_length=octet_length(stored_bytes)
             AND sha256=encode(pg_catalog.sha256(stored_bytes),'hex'));
-- S07: typed references and local acquisition shapes.
ALTER TABLE acquisition_plans ALTER byte_limit TYPE bigint, ALTER time_limit_ms TYPE bigint,
  ADD UNIQUE (plan_key, revision),
  ADD CHECK (num_nonnulls(source,resource,employer)=1),
  ADD CHECK (mode <> 'enumeration' OR source IS NOT NULL),
  ADD CHECK (mode <> 'monitoring' OR resource IS NOT NULL),
  ADD CHECK (cadence_seconds>0 AND peak_cadence_seconds>0),
  ADD CHECK (request_limit>0 AND byte_limit>0 AND time_limit_ms>0),
  ADD CHECK (decision_budget_usd>=0);
ALTER TABLE acquisition_decisions ALTER remaining_bytes TYPE bigint,
  ADD CHECK (recorded_at>=decided_at),
  ADD CHECK (remaining_requests>=0 AND remaining_bytes>=0),
  ADD CHECK (selection_probability BETWEEN 0 AND 1),
  ADD CHECK ((kind='schedule' AND within_run IS NULL AND chosen_link IS NULL)
      OR (kind='link_selection' AND within_run IS NOT NULL
          AND (outcome<>'selected' OR chosen_link IS NOT NULL)));
ALTER TABLE acquisition_runs ALTER run_order TYPE bigint,
  ADD CHECK (publication_status<>'published' OR status='completed'),
  ADD CHECK (status NOT IN ('completed','failed','cancelled') OR
             (finished_at IS NOT NULL AND result_recorded_at IS NOT NULL AND termination_reason IS NOT NULL)),
  ADD CHECK (started_at IS NULL OR started_at>=registered_at),
  ADD CHECK (finished_at IS NULL OR finished_at>=COALESCE(started_at,registered_at)),
  ADD CHECK (result_recorded_at IS NULL OR result_recorded_at>=COALESCE(finished_at,registered_at));
ALTER TABLE fetch_attempts ALTER bytes_received TYPE bigint,
  ADD CHECK (bytes_received>=0),
  ADD CHECK (status_code BETWEEN 100 AND 599),
  ADD CHECK (outcome<>'response' OR (status_code IS NOT NULL AND dispatched_at IS NOT NULL)),
  ADD CHECK (dispatched_at IS NULL OR dispatched_at>=reserved_at),
  ADD CHECK (finished_at IS NULL OR finished_at>=COALESCE(dispatched_at,reserved_at)),
  ADD CHECK (result_recorded_at IS NULL OR result_recorded_at>=COALESCE(finished_at,reserved_at)),
  ADD CHECK ((parent_attempt IS NULL)=(parent_relation IS NULL)),
  ADD CHECK (revalidated_representation IS NULL OR
              (outcome='response' AND status_code IS NOT DISTINCT FROM 304 AND variant_key IS NOT NULL));
ALTER TABLE captured_representations
  ADD CHECK (recorded_at>=captured_at),
  ADD CHECK ((kind='http_body' AND origin_attempt IS NOT NULL)
             OR (kind='rendered_dom' AND produced_by IS NOT NULL));
CREATE UNIQUE INDEX "v02_one_http_body_per_attempt" ON captured_representations(origin_attempt)
 WHERE kind='http_body';
ALTER TABLE coverage_assessments
  ADD CHECK (recorded_at>=assessed_at),
  ADD CHECK (NOT absence_safe OR
             (source IS NOT NULL AND capture_validity='valid' AND enumeration='complete_under_contract')),
  ADD CHECK (expected_members>=0 AND enumerated_members>=0 AND captured_members>=0
             AND valid_members>=0 AND skipped_members>=0 AND failed_members>=0);
ALTER TABLE link_occurrences ADD CHECK (ordinal>=0), ADD UNIQUE(document,ordinal);
ALTER TABLE evidence_locators ADD CHECK (block_ordinal>=0),
  ADD CHECK ((start_offset IS NULL)=(end_offset IS NULL)),
  ADD CHECK (start_offset IS NULL OR (start_offset>=0 AND end_offset>start_offset AND offset_unit IS NOT NULL));
ALTER TABLE discovery_outcomes ADD CHECK (kind<>'verified_source' OR source IS NOT NULL),
  ADD CHECK (kind<>'listing_discovered' OR listing IS NOT NULL);
-- Cross-table publication/revision/capture semantics use the audit in findings.sql.
-- Physical immutability, transaction ordering, privileges and scoped validation are
-- supplied by existing production publication adapters during integration, not this DDL.



-- M1-P01: extend four existing identity types without changing existing row shapes.
CREATE TABLE source_entry_resources (
  source_id bigint PRIMARY KEY REFERENCES sources(id),
  resource text NOT NULL REFERENCES resources(resource_id)
);
CREATE TABLE listing_version_application_urls (
  listing_version_id uuid PRIMARY KEY REFERENCES posting_versions(id),
  application_url text NOT NULL CHECK (jobwatch.url_identity(application_url,true) IS NOT NULL)
);
-- M1-P02: the collection run remains the single operational authority. The
-- extended record is optional, and its identity must be the existing UUID string.
ALTER TABLE acquisition_runs
  ADD COLUMN collection_run_id uuid UNIQUE,
  ADD COLUMN source_id bigint REFERENCES sources(id),
  ADD FOREIGN KEY (source_id,collection_run_id) REFERENCES collection_runs(source_id,id),
  ADD CHECK (collection_run_id IS NULL OR
       (source_id IS NOT NULL AND acquisition_run_id=collection_run_id::text)),
  ADD UNIQUE (acquisition_run_id,source_id);
-- M1-P03: same-source, same-version and same-run coverage constraints.
ALTER TABLE coverage_assessments ADD UNIQUE (coverage_assessment_id,run,source);
ALTER TABLE listing_observations
  ADD COLUMN source_id bigint NOT NULL,
  ADD FOREIGN KEY (listing,source_id) REFERENCES postings(posting_key,source_id),
  ADD FOREIGN KEY (run_ref,source_id) REFERENCES acquisition_runs(acquisition_run_id,source_id),
  ADD CHECK (outcome <> 'seen' OR (run_ref IS NOT NULL AND observed_at IS NOT NULL)),
  ADD CHECK (outcome <> 'absent_in_scope' OR coverage_ref IS NOT NULL),
  ADD FOREIGN KEY (coverage_ref,run_ref,source_id) REFERENCES coverage_assessments(coverage_assessment_id,run,source);
-- M1-P04: parsed legacy record, not HTTP body. Reference existing immutable bytes
-- without copying them or fabricating captures. Publication must verify digest.
ALTER TABLE document_versions
  ADD COLUMN retained_posting_version_id uuid UNIQUE REFERENCES posting_versions(id),
  ADD CHECK (retained_posting_version_id IS NULL OR (payload IS NULL AND origin_capture IS NULL));
-- M1-P05: index access patterns expected in M2/M3. No new retrieval runtime.
CREATE INDEX ON acquisition_runs (plan,registered_at);
CREATE INDEX ON fetch_attempts (run,reserved_at);
CREATE INDEX ON captured_representations (resource,captured_at);
CREATE INDEX ON coverage_assessments (run,recorded_at);
CREATE INDEX ON discovery_outcomes (run,recorded_at);
CREATE INDEX ON listing_observations (listing,recorded_at);
CREATE INDEX ON listing_observations (run_ref);
CREATE INDEX ON evidence_locators (document);
CREATE INDEX ON assertions (about,recorded_at) WHERE about IS NOT NULL;
CREATE INDEX ON assertions (about_employer,recorded_at) WHERE about_employer IS NOT NULL;
CREATE INDEX ON assertions (about_programme,recorded_at) WHERE about_programme IS NOT NULL;
CREATE INDEX ON assertions (about_opportunity,recorded_at) WHERE about_opportunity IS NOT NULL;
-- M1-P06: inert schema. No runtime writer before the publication adapter is
-- integrated and tested. Do not change owner permissions or ChatGPT read scope.


REVOKE ALL ON TABLE
  document_versions,
  recruitment_programmes,
  recruitment_opportunities,
  evidence_locators,
  transformations,
  resources,
  acquisition_decisions,
  acquisition_runs,
  fetch_attempts,
  payloads,
  captured_representations,
  link_occurrences,
  transformation_executions,
  document_derivations,
  acquisition_plans,
  coverage_assessments,
  execution_input_documents,
  execution_reference_versions,
  execution_input_captures,
  discovery_outcomes,
  coverage_evidence_captures,
  coverage_evidence_attempts,
  listing_observations,
  assertions,
  listing_version_documents,
  discovery_outcome_support,
  identity_claims,
  programme_membership_claims,
  role_claims,
  timing_claims,
  location_claims,
  qualification_claims,
  compensation_claims,
  condition_claims,
  assertion_support,
  assertion_derivations,
  assertion_supersessions,
  qualification_claim_subjects,
  source_entry_resources,
  listing_version_application_urls
  FROM PUBLIC, jobwatch_collector, jobwatch_owner;

GRANT SELECT ON TABLE
  document_versions,
  recruitment_programmes,
  recruitment_opportunities,
  evidence_locators,
  transformations,
  resources,
  acquisition_decisions,
  acquisition_runs,
  fetch_attempts,
  payloads,
  captured_representations,
  link_occurrences,
  transformation_executions,
  document_derivations,
  acquisition_plans,
  coverage_assessments,
  execution_input_documents,
  execution_reference_versions,
  execution_input_captures,
  discovery_outcomes,
  coverage_evidence_captures,
  coverage_evidence_attempts,
  listing_observations,
  assertions,
  listing_version_documents,
  discovery_outcome_support,
  identity_claims,
  programme_membership_claims,
  role_claims,
  timing_claims,
  location_claims,
  qualification_claims,
  compensation_claims,
  condition_claims,
  assertion_support,
  assertion_derivations,
  assertion_supersessions,
  qualification_claim_subjects,
  source_entry_resources,
  listing_version_application_urls
  TO jobwatch_collector, jobwatch_owner;

-- Existing agent roles must not acquire access to the new evidence tables.
DO $$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['jobwatch_chat_readonly','jobwatch_embedding_writer',
    'jobwatch_agent_readonly','jobwatch_agent_owner','jobwatch_calendar_reader','jobwatch_agent_evidence']
  LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname=role_name) THEN
      EXECUTE format('REVOKE ALL ON TABLE
        jobwatch.document_versions,
        jobwatch.recruitment_programmes,
        jobwatch.recruitment_opportunities,
        jobwatch.evidence_locators,
        jobwatch.transformations,
        jobwatch.resources,
        jobwatch.acquisition_decisions,
        jobwatch.acquisition_runs,
        jobwatch.fetch_attempts,
        jobwatch.payloads,
        jobwatch.captured_representations,
        jobwatch.link_occurrences,
        jobwatch.transformation_executions,
        jobwatch.acquisition_plans,
        jobwatch.coverage_assessments,
        jobwatch.discovery_outcomes,
        jobwatch.listing_observations,
        jobwatch.assertions,
        jobwatch.identity_claims,
        jobwatch.programme_membership_claims,
        jobwatch.role_claims,
        jobwatch.timing_claims,
        jobwatch.location_claims,
        jobwatch.qualification_claims,
        jobwatch.compensation_claims,
        jobwatch.condition_claims,
        jobwatch.document_derivations,
        jobwatch.execution_input_documents,
        jobwatch.execution_reference_versions,
        jobwatch.execution_input_captures,
        jobwatch.coverage_evidence_captures,
        jobwatch.coverage_evidence_attempts,
        jobwatch.listing_version_documents,
        jobwatch.discovery_outcome_support,
        jobwatch.assertion_support,
        jobwatch.assertion_derivations,
        jobwatch.assertion_supersessions,
        jobwatch.qualification_claim_subjects,
        jobwatch.source_entry_resources,
        jobwatch.listing_version_application_urls FROM %I', role_name);
    END IF;
  END LOOP;
END $$;

COMMENT ON TABLE acquisition_runs IS 'Optional richer receipt. Linked collection_runs remains the authority over enumeration ordering/publication.';
COMMENT ON TABLE document_versions IS 'Immutable representation; retained_posting_version_id refers to already stored parsed evidence, never an invented HTTP capture.';
COMMENT ON TABLE listing_observations IS 'Per-run observations. Scoped absence never establishes confirmed application closure.';
COMMENT ON TABLE assertions IS 'Revisable supported interpretation about exactly one subject. Runtime writes not enabled by 0016.';
