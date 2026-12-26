SET LOCAL search_path=jobwatch,pg_catalog;

-- M5 read projections over existing ontology relations. No changes to source,
-- owner, screening or calendar authority. Historical version time is the
-- retained reference clock, not a reconstructed database transaction time.
CREATE INDEX posting_versions_observation_history
  ON posting_versions(posting_key,observed_at,id);

CREATE VIEW research_version_history AS
SELECT v.id AS version_id,v.posting_key,p.provider,v.company,v.title,v.location_text,
       v.posting_url,v.origin,v.observed_at AS evidence_time,
       CASE WHEN v.origin='collector' THEN 'retained_collection_observation'
            ELSE coalesce(v.provenance->'captures'->0->>'observed_at_basis','unknown_legacy_reference')
       END AS evidence_time_basis,
       v.evidence_sha256,v.normalizer_version,
       v.description_text IS NOT NULL AS has_retained_description
FROM posting_versions v JOIN postings p USING(posting_key);

CREATE VIEW research_listing_analysis AS
SELECT ar.listing_version AS version_id,v.posting_key,v.evidence_time,v.evidence_time_basis,v.origin,
       ar.artifact_id,t.definition_key AS family,t.revision AS transformation_revision,
       e.executed_at,ar.output AS output_digest,p.byte_length AS output_bytes,
       CASE WHEN proj.input_manifest->'source_document' ? 'capture' THEN 'qualified_capture_member'
            WHEN proj.input_manifest->'source_document' ? 'evidence_origin' THEN 'retained_record_only'
            ELSE 'unverified_lineage' END AS analysis_evidence_basis,
       proj.input_manifest->'source_document'->>'capture' AS source_capture,
       proj.input_manifest->'source_document'->>'member_path' AS captured_member_path
FROM analysis_artifacts ar
JOIN research_version_history v ON v.version_id=ar.listing_version
JOIN transformation_executions e ON e.execution_id=ar.execution
JOIN transformations t ON t.transformation_id=e.operation
JOIN payloads p ON p.sha256=ar.output
LEFT JOIN analysis_artifacts proj ON proj.artifact_id=ar.input_manifest->'projection'->>'artifact'
  AND proj.listing_version=ar.listing_version AND proj.comparison_version IS NULL
WHERE ar.comparison_version IS NULL AND t.definition_key IN ('qualification','timing');

-- Exact candidate/review/abstention envelope, requested separately (response
-- caps remain in the existing SQL tool). ASCII JSON text avoids lossy JSONB
-- coercion of all source fields; no CAS, model receipts or manifests exposed.
CREATE VIEW research_analysis_envelopes AS
SELECT r.*,convert_from(p.stored_bytes,'UTF8') AS envelope_json
FROM research_listing_analysis r JOIN payloads p ON p.sha256=r.output_digest;

CREATE VIEW research_listing_claims AS
SELECT a.assertion_id,r.version_id,r.posting_key,r.evidence_time,r.evidence_time_basis,r.origin,
       r.artifact_id,r.family,r.transformation_revision,r.executed_at,r.analysis_evidence_basis,
       a.recorded_at,a.record_order,a.effective_from,a.effective_until,a.basis,a.scope_text,
       q.wording,q.modality::text AS modality,q.classification_code,
       NULL::text AS timing_kind,NULL::date AS earliest,NULL::date AS latest,
       NULL::text AS precision_label,NULL::text AS normalised_value
FROM assertions a JOIN research_listing_analysis r
  ON r.artifact_id=a.produced_by AND r.version_id=a.about AND r.family='qualification'
JOIN qualification_claims q ON q.assertion=a.assertion_id
WHERE a.basis='system_interpretation'
UNION ALL
SELECT a.assertion_id,r.version_id,r.posting_key,r.evidence_time,r.evidence_time_basis,r.origin,
       r.artifact_id,r.family,r.transformation_revision,r.executed_at,r.analysis_evidence_basis,
       a.recorded_at,a.record_order,a.effective_from,a.effective_until,a.basis,a.scope_text,
       t.wording,NULL::text,NULL::text,t.kind::text,t.earliest,t.latest,t.precision_label,t.normalised_value
FROM assertions a JOIN research_listing_analysis r
  ON r.artifact_id=a.produced_by AND r.version_id=a.about AND r.family='timing'
JOIN timing_claims t ON t.assertion=a.assertion_id
WHERE a.basis='system_interpretation';

CREATE VIEW research_claim_support AS
SELECT c.assertion_id,c.version_id,c.posting_key,c.recorded_at,
       loc.evidence_locator_id,loc.exact_quote,loc.start_offset,loc.end_offset,loc.offset_unit,
       loc.block_ordinal,src.field_path,src.document AS retained_document,doc.content_digest AS retained_digest,
       loc.document AS projected_document,pdoc.content_digest AS projected_digest
FROM research_listing_claims c
JOIN assertion_support s ON s.assertion_id=c.assertion_id
JOIN evidence_locators loc ON loc.evidence_locator_id=s.support_evidence_locator_id
JOIN evidence_locators src ON src.evidence_locator_id=loc.source_locator
JOIN document_versions doc ON doc.document_version_id=src.document AND doc.retained_posting_version_id=c.version_id
JOIN document_versions pdoc ON pdoc.document_version_id=loc.document
WHERE loc.offset_unit='unicode_codepoint' AND src.path_scheme='json_pointer';

-- Supersession is explicit, not inferred from newer timestamps or provenance.
CREATE VIEW research_claim_supersessions AS
SELECT a.assertion_id AS replacement_assertion,b.assertion_id AS superseded_assertion,
       a.recorded_at AS replacement_recorded_at,b.recorded_at AS superseded_recorded_at
FROM assertion_supersessions s
JOIN research_listing_claims a ON a.assertion_id=s.assertion_id
JOIN research_listing_claims b ON b.assertion_id=s.supersedes_assertion_id;

-- Actual M2 scoped observations only; never fill gaps with historical guesses.
CREATE VIEW research_listing_observations AS
SELECT o.observation_id,o.listing AS posting_key,o.seen_version AS version_id,o.outcome,
       o.observed_at,o.recorded_at,c.scope_key,c.capture_validity,c.enumeration,c.absence_safe
FROM listing_observations o LEFT JOIN coverage_assessments c ON c.coverage_assessment_id=o.coverage_ref;

CREATE VIEW research_analysis_failures AS
SELECT f.listing_version AS version_id,v.posting_key,f.node,f.recorded_at,f.reason
FROM analysis_failures f JOIN research_version_history v ON v.version_id=f.listing_version
WHERE f.comparison_version IS NULL AND f.node IN ('projection','annotated_document','qualification','timing','direct_fields')
  AND f.reason IN ('analysis_validation_failed','node_execution_failed');

REVOKE ALL ON research_version_history,research_listing_analysis,research_analysis_envelopes,
  research_listing_claims,research_claim_support,research_claim_supersessions,
  research_listing_observations,research_analysis_failures FROM PUBLIC;
GRANT SELECT ON research_version_history,research_listing_analysis,research_analysis_envelopes,
  research_listing_claims,research_claim_support,research_claim_supersessions,
  research_listing_observations,research_analysis_failures TO jobwatch_owner,jobwatch_collector;
-- Remote role access is separately opt-in; no default migration-time widening.

