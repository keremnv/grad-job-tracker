"""Reviewed physical relations introduced by migration 0016 (ontology v0.2)."""

ONTOLOGY_TABLES = ('document_versions', 'recruitment_programmes', 'recruitment_opportunities', 'evidence_locators',
                   'transformations', 'resources', 'acquisition_decisions', 'acquisition_runs',
                   'fetch_attempts', 'payloads', 'captured_representations', 'link_occurrences',
                   'transformation_executions', 'acquisition_plans', 'coverage_assessments',
                   'discovery_outcomes', 'listing_observations', 'assertions', 'identity_claims',
                   'programme_membership_claims', 'role_claims', 'timing_claims', 'location_claims',
                   'qualification_claims', 'compensation_claims', 'condition_claims', 'document_derivations',
                   'execution_input_documents', 'execution_reference_versions', 'execution_input_captures',
                   'coverage_evidence_captures', 'coverage_evidence_attempts', 'listing_version_documents',
                   'discovery_outcome_support', 'assertion_support', 'assertion_derivations',
                   'assertion_supersessions', 'qualification_claim_subjects', 'source_entry_resources',
                   'listing_version_application_urls')

ANALYSIS_TABLES = ('analysis_artifacts', 'analysis_artifact_inputs', 'analysis_failures')

RESOLUTION_TABLES = ('analysis_artifact_population',)

REGISTRATION_TABLES = ('employer_registrations', 'employer_registration_reviews', 'employer_identifier_claims')

SOURCE_REGISTRATION_TABLES = ('employer_registration_board_links',)
