-- Owner-side worklist. Pin these version IDs for the run. Screening is a selection rule only.
SELECT current_version_id FROM jobwatch.postings
WHERE status='listed' AND verdict IN ('priority','review') AND current_version_id IS NOT NULL
ORDER BY current_version_id;

-- Agent query for a single version. Keep the state even when there is no answer.
SELECT s.kind,s.state,s.open_mentions,c.value,c.scope_text,c.condition_text,c.wording,
       c.executed_at,c.transformation_revision,c.mapping_digest,c.assertion_id
FROM jobwatch.research_condition_state s
LEFT JOIN jobwatch.research_condition_claims c ON c.version_id=s.version_id
 AND c.kind=s.kind AND c.is_latest_interpretation
WHERE s.version_id=%s ORDER BY s.kind,c.assertion_id;

-- Historical interpretation. Both times bound the answer. Do not substitute today's version.
WITH chosen AS (
 SELECT artifact_id FROM jobwatch.research_condition_analysis
 WHERE version_id=%s AND evidence_time<=%s AND executed_at<=%s
 ORDER BY executed_at DESC,artifact_id DESC LIMIT 1
)
SELECT c.kind,c.value,c.scope_text,c.condition_text,c.wording,s.exact_quote,s.field_path,
       s.start_offset,s.end_offset,s.retained_digest
FROM chosen JOIN jobwatch.research_condition_claims c USING (artifact_id)
JOIN jobwatch.research_condition_support s USING (assertion_id)
ORDER BY c.assertion_id,s.start_offset;
