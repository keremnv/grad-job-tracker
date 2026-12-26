-- Educational claims and evidence. A missing analysis row means unprocessed.
SELECT r.version_id,r.posting_status,r.is_current_version,r.projection_status,r.review_count,
       r.executed_at,r.transformation_revision,r.grade_digest,c.degree_level,c.modality,c.classification_code,
       c.grade_comparator,c.wording,s.exact_quote,s.start_offset,s.end_offset,s.retained_digest,s.field_path
FROM jobwatch.research_education_analysis r
LEFT JOIN jobwatch.research_education_claims c ON c.artifact_id=r.artifact_id
LEFT JOIN jobwatch.research_education_support s ON s.assertion_id=c.assertion_id
WHERE r.version_id=%s AND r.is_latest_interpretation
ORDER BY c.assertion_id,s.start_offset;
