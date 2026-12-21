CREATE TYPE "Visibility" AS ENUM ('seen', 'absent_in_scope', 'inadequate_coverage', 'unchecked');
CREATE TYPE "EvidenceBasis" AS ENUM ('source_statement', 'system_interpretation', 'human_correction');
CREATE TYPE "Resolution" AS ENUM ('candidate', 'accepted', 'disputed', 'rejected');
CREATE TYPE "RoleKind" AS ENUM ('graduate_scheme', 'graduate_role', 'entry_level', 'internship', 'placement', 'expression_of_interest', 'other');
CREATE TYPE "TimingKind" AS ENUM ('published', 'opens', 'closes', 'valid_through', 'employment_start', 'graduation_window', 'intake', 'rolling', 'no_fixed_deadline', 'early_close_may_apply', 'applications_open', 'applications_closed');
CREATE TYPE "PlaceRole" AS ENUM ('offered', 'possible_placement', 'remote_residency', 'office_mention');
CREATE TYPE "Modality" AS ENUM ('required', 'preferred', 'accepted', 'explicitly_waived', 'unresolved');
CREATE TYPE "PayComponent" AS ENUM ('base', 'bonus', 'equity', 'allowance', 'other');
CREATE TYPE "ConditionKind" AS ENUM ('experience', 'sponsorship', 'work_authorisation', 'citizenship', 'clearance', 'application_step', 'employment_type', 'programme_duration');
CREATE TYPE "AcquisitionMode" AS ENUM ('enumeration', 'monitoring', 'exploration');
CREATE TYPE "AcquisitionDecisionKind" AS ENUM ('schedule', 'link_selection');
CREATE TYPE "AcquisitionDecisionOutcome" AS ENUM ('selected', 'deferred', 'skipped');
CREATE TYPE "AcquisitionRunStatus" AS ENUM ('registered', 'running', 'completed', 'failed', 'cancelled', 'unknown');
CREATE TYPE "PublicationStatus" AS ENUM ('pending', 'published', 'not_published', 'failed', 'superseded', 'not_applicable', 'unknown');
CREATE TYPE "FetchOutcome" AS ENUM ('reserved', 'response', 'transport_failure', 'aborted', 'unknown');
CREATE TYPE "CaptureKind" AS ENUM ('http_body', 'rendered_dom');
CREATE TYPE "CaptureCompleteness" AS ENUM ('complete', 'partial');
CREATE TYPE "CaptureValidity" AS ENUM ('valid', 'partial', 'invalid', 'unavailable', 'not_checked');
CREATE TYPE "EnumerationStatus" AS ENUM ('complete_under_contract', 'incomplete', 'unverified', 'not_applicable');
CREATE TYPE "DiscoveryKind" AS ENUM ('recruitment_hub', 'candidate_source', 'verified_source', 'listing_discovered');

CREATE TABLE "Employer" (
	employer_id TEXT NOT NULL,
	display_name TEXT NOT NULL,
	PRIMARY KEY (employer_id)
);
CREATE INDEX "ix_Employer_employer_id" ON "Employer" (employer_id);
COMMENT ON TABLE "Employer" IS 'An organisation identity. The display name is a label, not an identity key.';

CREATE TABLE "DocumentVersion" (
	document_version_id TEXT NOT NULL,
	content_digest TEXT NOT NULL,
	representation TEXT NOT NULL,
	origin_capture TEXT,
	payload TEXT,
	produced_by TEXT,
	PRIMARY KEY (document_version_id)
);
CREATE INDEX "ix_DocumentVersion_document_version_id" ON "DocumentVersion" (document_version_id);
COMMENT ON TABLE "DocumentVersion" IS 'One immutable source or derived representation. A locator must identify the representation it addresses.';

CREATE TABLE "RecruitmentProgramme" (
	recruitment_programme_id TEXT NOT NULL,
	programme_name TEXT NOT NULL,
	PRIMARY KEY (recruitment_programme_id)
);
CREATE INDEX "ix_RecruitmentProgramme_recruitment_programme_id" ON "RecruitmentProgramme" (recruitment_programme_id);
COMMENT ON TABLE "RecruitmentProgramme" IS 'Named programme across intakes. Its existence does not establish that applications are open.';

CREATE TABLE "RecruitmentOpportunity" (
	recruitment_opportunity_id TEXT NOT NULL,
	label TEXT,
	PRIMARY KEY (recruitment_opportunity_id)
);
CREATE INDEX "ix_RecruitmentOpportunity_recruitment_opportunity_id" ON "RecruitmentOpportunity" (recruitment_opportunity_id);
COMMENT ON TABLE "RecruitmentOpportunity" IS 'Optional identity for a particular intake or role. Several openings can belong to it.';

CREATE TABLE "EvidenceLocator" (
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
CREATE INDEX "ix_EvidenceLocator_evidence_locator_id" ON "EvidenceLocator" (evidence_locator_id);
COMMENT ON TABLE "EvidenceLocator" IS 'A field or a span on a particular immutable representation. A text span has a declared offset unit.';

CREATE TABLE "Transformation" (
	transformation_id TEXT NOT NULL,
	definition_key TEXT NOT NULL,
	revision TEXT NOT NULL,
	PRIMARY KEY (transformation_id)
);
CREATE INDEX "ix_Transformation_transformation_id" ON "Transformation" (transformation_id);
COMMENT ON TABLE "Transformation" IS 'One version of a declared operation. Dependency declarations stay with its contract.';

CREATE TABLE "Resource" (
	resource_id TEXT NOT NULL,
	uri TEXT NOT NULL,
	resource_kind TEXT,
	PRIMARY KEY (resource_id)
);
CREATE INDEX "ix_Resource_resource_id" ON "Resource" (resource_id);
COMMENT ON TABLE "Resource" IS 'Individually addressable resource. A link may identify a resource before any source is verified.';

CREATE TABLE "AcquisitionDecision" (
	acquisition_decision_id TEXT NOT NULL,
	plan TEXT NOT NULL,
	kind "AcquisitionDecisionKind" NOT NULL,
	outcome "AcquisitionDecisionOutcome" NOT NULL,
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
CREATE INDEX "ix_AcquisitionDecision_acquisition_decision_id" ON "AcquisitionDecision" (acquisition_decision_id);
COMMENT ON TABLE "AcquisitionDecision" IS 'Recorded selection or deferral of scheduled work or a link in an investigation. Retain the policy, eligible candidates or reproducible reference, and available resource bounds.';

CREATE TABLE "AcquisitionRun" (
	acquisition_run_id TEXT NOT NULL,
	plan TEXT NOT NULL,
	scheduled_by TEXT,
	scope_key TEXT NOT NULL,
	scope_definition TEXT NOT NULL,
	run_order INTEGER,
	status "AcquisitionRunStatus" NOT NULL,
	publication_status "PublicationStatus" NOT NULL,
	registered_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	started_at TIMESTAMP WITHOUT TIME ZONE,
	finished_at TIMESTAMP WITHOUT TIME ZONE,
	result_recorded_at TIMESTAMP WITHOUT TIME ZONE,
	termination_reason TEXT,
	PRIMARY KEY (acquisition_run_id)
);
CREATE INDEX "ix_AcquisitionRun_acquisition_run_id" ON "AcquisitionRun" (acquisition_run_id);
COMMENT ON TABLE "AcquisitionRun" IS 'Registered execution of one plan revision; terminal execution and publication status are separate. Preserve existing run registration, ordering and publication authority.';

CREATE TABLE "FetchAttempt" (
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
	outcome "FetchOutcome" NOT NULL,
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
CREATE INDEX "ix_FetchAttempt_fetch_attempt_id" ON "FetchAttempt" (fetch_attempt_id);
COMMENT ON TABLE "FetchAttempt" IS 'One network attempt reservation. Reserved and dispatched timestamps distinguish conservative accounting from known sends. A response or failure may yield no usable capture.';

CREATE TABLE "Payload" (
	sha256 TEXT NOT NULL,
	byte_length INTEGER NOT NULL,
	PRIMARY KEY (sha256)
);
CREATE INDEX "ix_Payload_sha256" ON "Payload" (sha256);
COMMENT ON TABLE "Payload" IS 'Immutable bounded stored byte sequence. Identifier is the lowercase hex SHA-256 of the stored representation bytes. Physical bytea storage is a reviewed SQL supplement.';

CREATE TABLE "CapturedRepresentation" (
	captured_representation_id TEXT NOT NULL,
	run TEXT NOT NULL,
	resource TEXT NOT NULL,
	origin_attempt TEXT,
	payload TEXT NOT NULL,
	kind "CaptureKind" NOT NULL,
	completeness "CaptureCompleteness" NOT NULL,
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
CREATE INDEX "ix_CapturedRepresentation_captured_representation_id" ON "CapturedRepresentation" (captured_representation_id);
COMMENT ON TABLE "CapturedRepresentation" IS 'HTTP body or rendered DOM retained in the acquisition layer. Partial bodies are distinct; a 304 receipt references the earlier representation through FetchAttempt.';

CREATE TABLE "LinkOccurrence" (
	link_occurrence_id TEXT NOT NULL,
	document TEXT NOT NULL,
	locator TEXT NOT NULL,
	destination TEXT NOT NULL,
	href TEXT NOT NULL,
	anchor_text TEXT,
	ordinal INTEGER NOT NULL,
	PRIMARY KEY (link_occurrence_id)
);
CREATE INDEX "ix_LinkOccurrence_link_occurrence_id" ON "LinkOccurrence" (link_occurrence_id);
COMMENT ON TABLE "LinkOccurrence" IS 'An observed link within one immutable document. Repeated occurrences of the same destination remain identifiable.';

CREATE TABLE "Source" (
	source_id TEXT NOT NULL,
	provider TEXT NOT NULL,
	scope_key TEXT NOT NULL,
	entry_resource TEXT,
	associated_employer TEXT,
	PRIMARY KEY (source_id),
	FOREIGN KEY(entry_resource) REFERENCES "Resource" (resource_id),
	FOREIGN KEY(associated_employer) REFERENCES "Employer" (employer_id)
);
CREATE INDEX "ix_Source_source_id" ON "Source" (source_id);
COMMENT ON TABLE "Source" IS 'A scoped provider endpoint or employer page. A board is not necessarily one employer.';

CREATE TABLE "Execution" (
	execution_id TEXT NOT NULL,
	operation TEXT NOT NULL,
	executed_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (execution_id),
	FOREIGN KEY(operation) REFERENCES "Transformation" (transformation_id)
);
CREATE INDEX "ix_Execution_execution_id" ON "Execution" (execution_id);
COMMENT ON TABLE "Execution" IS 'Actual run and inputs, including reference data versions. An execution may produce no assertions.';

CREATE TABLE "DocumentVersion_derived_from" (
	"DocumentVersion_document_version_id" TEXT,
	derived_from_document_version_id TEXT,
	PRIMARY KEY ("DocumentVersion_document_version_id", derived_from_document_version_id),
	FOREIGN KEY("DocumentVersion_document_version_id") REFERENCES "DocumentVersion" (document_version_id),
	FOREIGN KEY(derived_from_document_version_id) REFERENCES "DocumentVersion" (document_version_id)
);
CREATE INDEX "ix_DocumentVersion_derived_from_DocumentVersion_documen_e8bb" ON "DocumentVersion_derived_from" ("DocumentVersion_document_version_id");
CREATE INDEX "ix_DocumentVersion_derived_from_derived_from_document_v_7274" ON "DocumentVersion_derived_from" (derived_from_document_version_id);
COMMENT ON TABLE "DocumentVersion_derived_from" IS 'None';
COMMENT ON COLUMN "DocumentVersion_derived_from"."DocumentVersion_document_version_id" IS 'Autocreated FK slot';

CREATE TABLE "RecruitmentListing" (
	recruitment_listing_id TEXT NOT NULL,
	source TEXT NOT NULL,
	native_key TEXT,
	PRIMARY KEY (recruitment_listing_id),
	FOREIGN KEY(source) REFERENCES "Source" (source_id)
);
CREATE INDEX "ix_RecruitmentListing_recruitment_listing_id" ON "RecruitmentListing" (recruitment_listing_id);
COMMENT ON TABLE "RecruitmentListing" IS 'Stable source-scoped advert. Use the existing posting key. Native IDs are evidence for matching, subject to reuse.';

CREATE TABLE "AcquisitionPlan" (
	acquisition_plan_id TEXT NOT NULL,
	plan_key TEXT NOT NULL,
	revision TEXT NOT NULL,
	mode "AcquisitionMode" NOT NULL,
	source TEXT,
	resource TEXT,
	employer TEXT,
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
	FOREIGN KEY(source) REFERENCES "Source" (source_id),
	FOREIGN KEY(resource) REFERENCES "Resource" (resource_id),
	FOREIGN KEY(employer) REFERENCES "Employer" (employer_id)
);
CREATE INDEX "ix_AcquisitionPlan_acquisition_plan_id" ON "AcquisitionPlan" (acquisition_plan_id);
COMMENT ON TABLE "AcquisitionPlan" IS 'Versioned acquisition policy over one source, resource or employer. Scope definition and schedule specification are versioned configuration, not a new policy language.';

CREATE TABLE "CoverageAssessment" (
	coverage_assessment_id TEXT NOT NULL,
	run TEXT NOT NULL,
	source TEXT,
	scope_key TEXT NOT NULL,
	scope_definition TEXT NOT NULL,
	contract_revision TEXT NOT NULL,
	capture_validity "CaptureValidity" NOT NULL,
	enumeration "EnumerationStatus" NOT NULL,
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
	FOREIGN KEY(run) REFERENCES "AcquisitionRun" (acquisition_run_id),
	FOREIGN KEY(source) REFERENCES "Source" (source_id),
	FOREIGN KEY(supersedes) REFERENCES "CoverageAssessment" (coverage_assessment_id)
);
CREATE INDEX "ix_CoverageAssessment_coverage_assessment_id" ON "CoverageAssessment" (coverage_assessment_id);
COMMENT ON TABLE "CoverageAssessment" IS 'Evidence-backed determination of coverage for a run and explicitly defined scope. Counts are optional where unknown. Absence entitlement is a deterministic scoped conclusion, separate from publication.';

CREATE TABLE "Execution_input_documents" (
	"Execution_execution_id" TEXT,
	input_documents_document_version_id TEXT,
	PRIMARY KEY ("Execution_execution_id", input_documents_document_version_id),
	FOREIGN KEY("Execution_execution_id") REFERENCES "Execution" (execution_id),
	FOREIGN KEY(input_documents_document_version_id) REFERENCES "DocumentVersion" (document_version_id)
);
CREATE INDEX "ix_Execution_input_documents_Execution_execution_id" ON "Execution_input_documents" ("Execution_execution_id");
CREATE INDEX "ix_Execution_input_documents_input_documents_document_v_bc05" ON "Execution_input_documents" (input_documents_document_version_id);
COMMENT ON TABLE "Execution_input_documents" IS 'None';
COMMENT ON COLUMN "Execution_input_documents"."Execution_execution_id" IS 'Autocreated FK slot';

CREATE TABLE "Execution_reference_versions" (
	"Execution_execution_id" TEXT,
	reference_versions TEXT,
	PRIMARY KEY ("Execution_execution_id", reference_versions),
	FOREIGN KEY("Execution_execution_id") REFERENCES "Execution" (execution_id)
);
CREATE INDEX "ix_Execution_reference_versions_reference_versions" ON "Execution_reference_versions" (reference_versions);
CREATE INDEX "ix_Execution_reference_versions_Execution_execution_id" ON "Execution_reference_versions" ("Execution_execution_id");
COMMENT ON TABLE "Execution_reference_versions" IS 'None';
COMMENT ON COLUMN "Execution_reference_versions"."Execution_execution_id" IS 'Autocreated FK slot';

CREATE TABLE "Execution_input_captures" (
	"Execution_execution_id" TEXT,
	input_captures_captured_representation_id TEXT,
	PRIMARY KEY ("Execution_execution_id", input_captures_captured_representation_id),
	FOREIGN KEY("Execution_execution_id") REFERENCES "Execution" (execution_id),
	FOREIGN KEY(input_captures_captured_representation_id) REFERENCES "CapturedRepresentation" (captured_representation_id)
);
CREATE INDEX "ix_Execution_input_captures_input_captures_captured_rep_bb75" ON "Execution_input_captures" (input_captures_captured_representation_id);
CREATE INDEX "ix_Execution_input_captures_Execution_execution_id" ON "Execution_input_captures" ("Execution_execution_id");
COMMENT ON TABLE "Execution_input_captures" IS 'None';
COMMENT ON COLUMN "Execution_input_captures"."Execution_execution_id" IS 'Autocreated FK slot';

CREATE TABLE "ListingVersion" (
	listing_version_id TEXT NOT NULL,
	listing TEXT NOT NULL,
	title TEXT,
	advertised_url TEXT,
	application_url TEXT,
	PRIMARY KEY (listing_version_id),
	FOREIGN KEY(listing) REFERENCES "RecruitmentListing" (recruitment_listing_id)
);
CREATE INDEX "ix_ListingVersion_listing_version_id" ON "ListingVersion" (listing_version_id);
COMMENT ON TABLE "ListingVersion" IS 'An immutable occurrence of advert content. Multiple observations may reuse this version.';

CREATE TABLE "DiscoveryOutcome" (
	discovery_outcome_id TEXT NOT NULL,
	run TEXT NOT NULL,
	resource TEXT NOT NULL,
	decision TEXT,
	kind "DiscoveryKind" NOT NULL,
	status "Resolution" NOT NULL,
	source TEXT,
	listing TEXT,
	opportunity TEXT,
	produced_by TEXT NOT NULL,
	supersedes TEXT,
	recorded_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (discovery_outcome_id),
	FOREIGN KEY(run) REFERENCES "AcquisitionRun" (acquisition_run_id),
	FOREIGN KEY(resource) REFERENCES "Resource" (resource_id),
	FOREIGN KEY(decision) REFERENCES "AcquisitionDecision" (acquisition_decision_id),
	FOREIGN KEY(source) REFERENCES "Source" (source_id),
	FOREIGN KEY(listing) REFERENCES "RecruitmentListing" (recruitment_listing_id),
	FOREIGN KEY(opportunity) REFERENCES "RecruitmentOpportunity" (recruitment_opportunity_id),
	FOREIGN KEY(produced_by) REFERENCES "Execution" (execution_id),
	FOREIGN KEY(supersedes) REFERENCES "DiscoveryOutcome" (discovery_outcome_id)
);
CREATE INDEX "ix_DiscoveryOutcome_discovery_outcome_id" ON "DiscoveryOutcome" (discovery_outcome_id);
COMMENT ON TABLE "DiscoveryOutcome" IS 'Versioned supported discovery interpretation; never treats an unvisited target, budget exhaustion or absence of findings as a negative label.';

CREATE TABLE "CoverageAssessment_evidence_captures" (
	"CoverageAssessment_coverage_assessment_id" TEXT,
	evidence_captures_captured_representation_id TEXT,
	PRIMARY KEY ("CoverageAssessment_coverage_assessment_id", evidence_captures_captured_representation_id),
	FOREIGN KEY("CoverageAssessment_coverage_assessment_id") REFERENCES "CoverageAssessment" (coverage_assessment_id),
	FOREIGN KEY(evidence_captures_captured_representation_id) REFERENCES "CapturedRepresentation" (captured_representation_id)
);
CREATE INDEX "ix_CoverageAssessment_evidence_captures_CoverageAssessm_82d8" ON "CoverageAssessment_evidence_captures" ("CoverageAssessment_coverage_assessment_id");
CREATE INDEX "ix_CoverageAssessment_evidence_captures_evidence_captur_aa2c" ON "CoverageAssessment_evidence_captures" (evidence_captures_captured_representation_id);
COMMENT ON TABLE "CoverageAssessment_evidence_captures" IS 'None';
COMMENT ON COLUMN "CoverageAssessment_evidence_captures"."CoverageAssessment_coverage_assessment_id" IS 'Autocreated FK slot';

CREATE TABLE "CoverageAssessment_evidence_attempts" (
	"CoverageAssessment_coverage_assessment_id" TEXT,
	evidence_attempts_fetch_attempt_id TEXT,
	PRIMARY KEY ("CoverageAssessment_coverage_assessment_id", evidence_attempts_fetch_attempt_id),
	FOREIGN KEY("CoverageAssessment_coverage_assessment_id") REFERENCES "CoverageAssessment" (coverage_assessment_id),
	FOREIGN KEY(evidence_attempts_fetch_attempt_id) REFERENCES "FetchAttempt" (fetch_attempt_id)
);
CREATE INDEX "ix_CoverageAssessment_evidence_attempts_CoverageAssessm_5740" ON "CoverageAssessment_evidence_attempts" ("CoverageAssessment_coverage_assessment_id");
CREATE INDEX "ix_CoverageAssessment_evidence_attempts_evidence_attemp_a567" ON "CoverageAssessment_evidence_attempts" (evidence_attempts_fetch_attempt_id);
COMMENT ON TABLE "CoverageAssessment_evidence_attempts" IS 'None';
COMMENT ON COLUMN "CoverageAssessment_evidence_attempts"."CoverageAssessment_coverage_assessment_id" IS 'Autocreated FK slot';

CREATE TABLE "Observation" (
	observation_id TEXT NOT NULL,
	listing TEXT NOT NULL,
	window_ref TEXT NOT NULL,
	run_ref TEXT,
	outcome "Visibility" NOT NULL,
	coverage_ref TEXT,
	seen_version TEXT,
	observed_at TIMESTAMP WITHOUT TIME ZONE,
	recorded_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (observation_id),
	FOREIGN KEY(listing) REFERENCES "RecruitmentListing" (recruitment_listing_id),
	FOREIGN KEY(run_ref) REFERENCES "AcquisitionRun" (acquisition_run_id),
	FOREIGN KEY(coverage_ref) REFERENCES "CoverageAssessment" (coverage_assessment_id),
	FOREIGN KEY(seen_version) REFERENCES "ListingVersion" (listing_version_id)
);
CREATE INDEX "ix_Observation_observation_id" ON "Observation" (observation_id);
COMMENT ON TABLE "Observation" IS 'Per-listing visibility projection from scoped coverage and runs. A missing historical window remains unknown. Existing operational receipts provide the authority.';

CREATE TABLE "Assertion" (
	assertion_id TEXT NOT NULL,
	about TEXT,
	basis "EvidenceBasis" NOT NULL,
	produced_by TEXT NOT NULL,
	recorded_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	effective_from TIMESTAMP WITHOUT TIME ZONE,
	effective_until TIMESTAMP WITHOUT TIME ZONE,
	record_order INTEGER NOT NULL,
	scope_text TEXT,
	revision_reason TEXT,
	about_employer TEXT,
	about_programme TEXT,
	about_opportunity TEXT,
	PRIMARY KEY (assertion_id),
	FOREIGN KEY(about) REFERENCES "ListingVersion" (listing_version_id),
	FOREIGN KEY(produced_by) REFERENCES "Execution" (execution_id),
	FOREIGN KEY(about_employer) REFERENCES "Employer" (employer_id),
	FOREIGN KEY(about_programme) REFERENCES "RecruitmentProgramme" (recruitment_programme_id),
	FOREIGN KEY(about_opportunity) REFERENCES "RecruitmentOpportunity" (recruitment_opportunity_id)
);
CREATE INDEX "ix_Assertion_assertion_id" ON "Assertion" (assertion_id);
COMMENT ON TABLE "Assertion" IS 'Independently revisable reading about exactly one typed subject. A listing-version subject retains C1 semantics. Standalone employer, programme and opportunity claims do not automatically apply to constituent listings. Exactly one published typed detail.';

CREATE TABLE "ListingVersion_documents" (
	"ListingVersion_listing_version_id" TEXT,
	documents_document_version_id TEXT,
	PRIMARY KEY ("ListingVersion_listing_version_id", documents_document_version_id),
	FOREIGN KEY("ListingVersion_listing_version_id") REFERENCES "ListingVersion" (listing_version_id),
	FOREIGN KEY(documents_document_version_id) REFERENCES "DocumentVersion" (document_version_id)
);
CREATE INDEX "ix_ListingVersion_documents_ListingVersion_listing_version_id" ON "ListingVersion_documents" ("ListingVersion_listing_version_id");
CREATE INDEX "ix_ListingVersion_documents_documents_document_version_id" ON "ListingVersion_documents" (documents_document_version_id);
COMMENT ON TABLE "ListingVersion_documents" IS 'None';
COMMENT ON COLUMN "ListingVersion_documents"."ListingVersion_listing_version_id" IS 'Autocreated FK slot';

CREATE TABLE "DiscoveryOutcome_support" (
	"DiscoveryOutcome_discovery_outcome_id" TEXT,
	support_evidence_locator_id TEXT,
	PRIMARY KEY ("DiscoveryOutcome_discovery_outcome_id", support_evidence_locator_id),
	FOREIGN KEY("DiscoveryOutcome_discovery_outcome_id") REFERENCES "DiscoveryOutcome" (discovery_outcome_id),
	FOREIGN KEY(support_evidence_locator_id) REFERENCES "EvidenceLocator" (evidence_locator_id)
);
CREATE INDEX "ix_DiscoveryOutcome_support_DiscoveryOutcome_discovery__7de8" ON "DiscoveryOutcome_support" ("DiscoveryOutcome_discovery_outcome_id");
CREATE INDEX "ix_DiscoveryOutcome_support_support_evidence_locator_id" ON "DiscoveryOutcome_support" (support_evidence_locator_id);
COMMENT ON TABLE "DiscoveryOutcome_support" IS 'None';
COMMENT ON COLUMN "DiscoveryOutcome_support"."DiscoveryOutcome_discovery_outcome_id" IS 'Autocreated FK slot';

CREATE TABLE "IdentityClaim" (
	identity_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	status "Resolution" NOT NULL,
	employer TEXT,
	opportunity TEXT,
	programme TEXT,
	PRIMARY KEY (identity_claim_id),
	FOREIGN KEY(assertion) REFERENCES "Assertion" (assertion_id),
	FOREIGN KEY(employer) REFERENCES "Employer" (employer_id),
	FOREIGN KEY(opportunity) REFERENCES "RecruitmentOpportunity" (recruitment_opportunity_id),
	FOREIGN KEY(programme) REFERENCES "RecruitmentProgramme" (recruitment_programme_id)
);
CREATE INDEX "ix_IdentityClaim_identity_claim_id" ON "IdentityClaim" (identity_claim_id);
COMMENT ON TABLE "IdentityClaim" IS 'A proposed or resolved link. One target per assertion. Independent targets can be revised separately.';

CREATE TABLE "ProgrammeMembershipClaim" (
	programme_membership_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	status "Resolution" NOT NULL,
	opportunity TEXT NOT NULL,
	programme TEXT NOT NULL,
	PRIMARY KEY (programme_membership_claim_id),
	FOREIGN KEY(assertion) REFERENCES "Assertion" (assertion_id),
	FOREIGN KEY(opportunity) REFERENCES "RecruitmentOpportunity" (recruitment_opportunity_id),
	FOREIGN KEY(programme) REFERENCES "RecruitmentProgramme" (recruitment_programme_id)
);
CREATE INDEX "ix_ProgrammeMembershipClaim_programme_membership_claim_id" ON "ProgrammeMembershipClaim" (programme_membership_claim_id);
COMMENT ON TABLE "ProgrammeMembershipClaim" IS 'Supported link of a particular opportunity to a named programme, with a listing-version or matching opportunity subject.';

CREATE TABLE "RoleClaim" (
	role_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	kind "RoleKind" NOT NULL,
	occupation_uri TEXT,
	PRIMARY KEY (role_claim_id),
	FOREIGN KEY(assertion) REFERENCES "Assertion" (assertion_id)
);
CREATE INDEX "ix_RoleClaim_role_claim_id" ON "RoleClaim" (role_claim_id);
COMMENT ON TABLE "RoleClaim" IS 'Classification, with optional external occupation identifier. An intake year is separate.';

CREATE TABLE "TimingClaim" (
	timing_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	kind "TimingKind" NOT NULL,
	wording TEXT NOT NULL,
	earliest DATE,
	latest DATE,
	precision_label TEXT,
	instant TIMESTAMP WITHOUT TIME ZONE,
	zone_name TEXT,
	normalised_value TEXT,
	PRIMARY KEY (timing_claim_id),
	FOREIGN KEY(assertion) REFERENCES "Assertion" (assertion_id)
);
CREATE INDEX "ix_TimingClaim_timing_claim_id" ON "TimingClaim" (timing_claim_id);
COMMENT ON TABLE "TimingClaim" IS 'A source event, window or policy. Retain wording and precision. Never fill in missing calendar components.';

CREATE TABLE "LocationClaim" (
	location_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	place TEXT NOT NULL,
	role "PlaceRole" NOT NULL,
	working_pattern TEXT,
	PRIMARY KEY (location_claim_id),
	FOREIGN KEY(assertion) REFERENCES "Assertion" (assertion_id)
);
CREATE INDEX "ix_LocationClaim_location_claim_id" ON "LocationClaim" (location_claim_id);
COMMENT ON TABLE "LocationClaim" IS 'Meaning of a location in context. A company office need not be offered.';

CREATE TABLE "QualificationClaim" (
	qualification_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	modality "Modality" NOT NULL,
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
	FOREIGN KEY(assertion) REFERENCES "Assertion" (assertion_id)
);
CREATE INDEX "ix_QualificationClaim_qualification_claim_id" ON "QualificationClaim" (qualification_claim_id);
COMMENT ON TABLE "QualificationClaim" IS 'A single contextualised pathway. Alternatives share a group only when supported. A background need not imply a degree.';

CREATE TABLE "CompensationClaim" (
	compensation_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	component "PayComponent" NOT NULL,
	wording TEXT NOT NULL,
	lower_amount NUMERIC,
	upper_amount NUMERIC,
	currency TEXT,
	period TEXT,
	PRIMARY KEY (compensation_claim_id),
	FOREIGN KEY(assertion) REFERENCES "Assertion" (assertion_id)
);
CREATE INDEX "ix_CompensationClaim_compensation_claim_id" ON "CompensationClaim" (compensation_claim_id);
COMMENT ON TABLE "CompensationClaim" IS 'One advertised component and period within its stated scope. Preserve the original wording.';

CREATE TABLE "ConditionClaim" (
	condition_claim_id TEXT NOT NULL,
	assertion TEXT NOT NULL,
	kind "ConditionKind" NOT NULL,
	modality "Modality" NOT NULL,
	wording TEXT NOT NULL,
	PRIMARY KEY (condition_claim_id),
	FOREIGN KEY(assertion) REFERENCES "Assertion" (assertion_id)
);
CREATE INDEX "ix_ConditionClaim_condition_claim_id" ON "ConditionClaim" (condition_claim_id);
COMMENT ON TABLE "ConditionClaim" IS 'A scoped condition or process clause. Preserve alternative and exception language.';

CREATE TABLE "Assertion_support" (
	"Assertion_assertion_id" TEXT,
	support_evidence_locator_id TEXT,
	PRIMARY KEY ("Assertion_assertion_id", support_evidence_locator_id),
	FOREIGN KEY("Assertion_assertion_id") REFERENCES "Assertion" (assertion_id),
	FOREIGN KEY(support_evidence_locator_id) REFERENCES "EvidenceLocator" (evidence_locator_id)
);
CREATE INDEX "ix_Assertion_support_Assertion_assertion_id" ON "Assertion_support" ("Assertion_assertion_id");
CREATE INDEX "ix_Assertion_support_support_evidence_locator_id" ON "Assertion_support" (support_evidence_locator_id);
COMMENT ON TABLE "Assertion_support" IS 'None';
COMMENT ON COLUMN "Assertion_support"."Assertion_assertion_id" IS 'Autocreated FK slot';

CREATE TABLE "Assertion_derived_from" (
	"Assertion_assertion_id" TEXT,
	derived_from_assertion_id TEXT,
	PRIMARY KEY ("Assertion_assertion_id", derived_from_assertion_id),
	FOREIGN KEY("Assertion_assertion_id") REFERENCES "Assertion" (assertion_id),
	FOREIGN KEY(derived_from_assertion_id) REFERENCES "Assertion" (assertion_id)
);
CREATE INDEX "ix_Assertion_derived_from_derived_from_assertion_id" ON "Assertion_derived_from" (derived_from_assertion_id);
CREATE INDEX "ix_Assertion_derived_from_Assertion_assertion_id" ON "Assertion_derived_from" ("Assertion_assertion_id");
COMMENT ON TABLE "Assertion_derived_from" IS 'None';
COMMENT ON COLUMN "Assertion_derived_from"."Assertion_assertion_id" IS 'Autocreated FK slot';

CREATE TABLE "Assertion_supersedes" (
	"Assertion_assertion_id" TEXT,
	supersedes_assertion_id TEXT,
	PRIMARY KEY ("Assertion_assertion_id", supersedes_assertion_id),
	FOREIGN KEY("Assertion_assertion_id") REFERENCES "Assertion" (assertion_id),
	FOREIGN KEY(supersedes_assertion_id) REFERENCES "Assertion" (assertion_id)
);
CREATE INDEX "ix_Assertion_supersedes_supersedes_assertion_id" ON "Assertion_supersedes" (supersedes_assertion_id);
CREATE INDEX "ix_Assertion_supersedes_Assertion_assertion_id" ON "Assertion_supersedes" ("Assertion_assertion_id");
COMMENT ON TABLE "Assertion_supersedes" IS 'None';
COMMENT ON COLUMN "Assertion_supersedes"."Assertion_assertion_id" IS 'Autocreated FK slot';

CREATE TABLE "QualificationClaim_subjects" (
	"QualificationClaim_qualification_claim_id" TEXT,
	subjects TEXT,
	PRIMARY KEY ("QualificationClaim_qualification_claim_id", subjects),
	FOREIGN KEY("QualificationClaim_qualification_claim_id") REFERENCES "QualificationClaim" (qualification_claim_id)
);
CREATE INDEX "ix_QualificationClaim_subjects_subjects" ON "QualificationClaim_subjects" (subjects);
CREATE INDEX "ix_QualificationClaim_subjects_QualificationClaim_quali_6891" ON "QualificationClaim_subjects" ("QualificationClaim_qualification_claim_id");
COMMENT ON TABLE "QualificationClaim_subjects" IS 'None';
COMMENT ON COLUMN "QualificationClaim_subjects"."QualificationClaim_qualification_claim_id" IS 'Autocreated FK slot';
ALTER TABLE "LinkOccurrence" ADD FOREIGN KEY(destination) REFERENCES "Resource" (resource_id);
ALTER TABLE "FetchAttempt" ADD FOREIGN KEY(parent_attempt) REFERENCES "FetchAttempt" (fetch_attempt_id);
ALTER TABLE "FetchAttempt" ADD FOREIGN KEY(revalidated_representation) REFERENCES "CapturedRepresentation" (captured_representation_id);
ALTER TABLE "LinkOccurrence" ADD FOREIGN KEY(document) REFERENCES "DocumentVersion" (document_version_id);
ALTER TABLE "AcquisitionDecision" ADD FOREIGN KEY(plan) REFERENCES "AcquisitionPlan" (acquisition_plan_id);
ALTER TABLE "AcquisitionRun" ADD FOREIGN KEY(plan) REFERENCES "AcquisitionPlan" (acquisition_plan_id);
ALTER TABLE "EvidenceLocator" ADD FOREIGN KEY(source_locator) REFERENCES "EvidenceLocator" (evidence_locator_id);
ALTER TABLE "CapturedRepresentation" ADD FOREIGN KEY(run) REFERENCES "AcquisitionRun" (acquisition_run_id);
ALTER TABLE "AcquisitionDecision" ADD FOREIGN KEY(within_run) REFERENCES "AcquisitionRun" (acquisition_run_id);
ALTER TABLE "CapturedRepresentation" ADD FOREIGN KEY(resource) REFERENCES "Resource" (resource_id);
ALTER TABLE "DocumentVersion" ADD FOREIGN KEY(produced_by) REFERENCES "Execution" (execution_id);
ALTER TABLE "AcquisitionRun" ADD FOREIGN KEY(scheduled_by) REFERENCES "AcquisitionDecision" (acquisition_decision_id);
ALTER TABLE "AcquisitionDecision" ADD FOREIGN KEY(chosen_link) REFERENCES "LinkOccurrence" (link_occurrence_id);
ALTER TABLE "FetchAttempt" ADD FOREIGN KEY(run) REFERENCES "AcquisitionRun" (acquisition_run_id);
ALTER TABLE "CapturedRepresentation" ADD FOREIGN KEY(origin_attempt) REFERENCES "FetchAttempt" (fetch_attempt_id);
ALTER TABLE "CapturedRepresentation" ADD FOREIGN KEY(payload) REFERENCES "Payload" (sha256);
ALTER TABLE "DocumentVersion" ADD FOREIGN KEY(payload) REFERENCES "Payload" (sha256);
ALTER TABLE "CapturedRepresentation" ADD FOREIGN KEY(produced_by) REFERENCES "Execution" (execution_id);
ALTER TABLE "FetchAttempt" ADD FOREIGN KEY(resource) REFERENCES "Resource" (resource_id);
ALTER TABLE "DocumentVersion" ADD FOREIGN KEY(origin_capture) REFERENCES "CapturedRepresentation" (captured_representation_id);
ALTER TABLE "LinkOccurrence" ADD FOREIGN KEY(locator) REFERENCES "EvidenceLocator" (evidence_locator_id);
ALTER TABLE "EvidenceLocator" ADD FOREIGN KEY(document) REFERENCES "DocumentVersion" (document_version_id);
ALTER TABLE "FetchAttempt" ADD FOREIGN KEY(decision) REFERENCES "AcquisitionDecision" (acquisition_decision_id);

