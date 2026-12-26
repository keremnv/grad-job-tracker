-- Experimental owner research after 0024. No online grants.
SET LOCAL search_path = jobwatch, pg_catalog;
CREATE VIEW research_education_analysis AS
SELECT v.version_id,v.posting_key,v.evidence_time,v.evidence_time_basis,v.origin,v.company,v.title,
       p.current_version_id IS NOT DISTINCT FROM v.version_id AS is_current_version,p.status AS posting_status,
       ar.artifact_id,t.revision AS transformation_revision,ar.input_manifest->'grade_codes'->>'digest' AS grade_digest,
       e.executed_at,ar.output AS output_digest,
       row_number() OVER (PARTITION BY v.version_id ORDER BY e.executed_at DESC, ar.artifact_id DESC)=1 AS is_latest_interpretation,
       jsonb_array_length(x.envelope->'unresolved') +
       (SELECT count(*) FROM jsonb_array_elements(x.envelope->'candidates') c WHERE jsonb_array_length(c->'review_reasons')>0) AS review_count,
       x.envelope->>'status' AS projection_status
FROM analysis_artifacts ar
JOIN transformation_executions e ON e.execution_id=ar.execution
JOIN transformations t ON t.transformation_id=e.operation AND t.definition_key='education'
JOIN research_version_history v ON v.version_id=ar.listing_version
JOIN postings p ON p.posting_key=v.posting_key
JOIN payloads y ON y.sha256=ar.output
CROSS JOIN LATERAL (SELECT convert_from(y.stored_bytes,'UTF8')::jsonb AS envelope) x
WHERE ar.comparison_version IS NULL;

CREATE VIEW research_education_claims AS
SELECT r.*,a.assertion_id,a.scope_text,a.recorded_at,q.wording,q.modality::text AS modality,
       q.degree_level,q.classification_code,q.grade_comparator
FROM research_education_analysis r
JOIN assertions a ON a.produced_by=r.artifact_id AND a.about=r.version_id AND a.basis='system_interpretation'
JOIN qualification_claims q ON q.assertion=a.assertion_id;

CREATE VIEW research_education_support AS
SELECT c.assertion_id,c.version_id,loc.exact_quote,loc.start_offset,loc.end_offset,loc.offset_unit,
       loc.block_ordinal,src.field_path,src.document AS retained_document,doc.content_digest AS retained_digest,
       loc.document AS projected_document,pdoc.content_digest AS projected_digest
FROM research_education_claims c
JOIN assertion_support s ON s.assertion_id=c.assertion_id
JOIN evidence_locators loc ON loc.evidence_locator_id=s.support_evidence_locator_id
JOIN evidence_locators src ON src.evidence_locator_id=loc.source_locator
JOIN document_versions doc ON doc.document_version_id=src.document AND doc.retained_posting_version_id=c.version_id
JOIN document_versions pdoc ON pdoc.document_version_id=loc.document;

REVOKE ALL ON research_education_analysis,research_education_claims,research_education_support FROM PUBLIC;
GRANT SELECT ON research_education_analysis,research_education_claims,research_education_support TO jobwatch_owner,jobwatch_collector;
