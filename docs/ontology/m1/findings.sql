SET search_path = jobwatch, pg_catalog;
-- Read-only batch diagnostics; invoke against affected publication in the transaction.
-- This full-corpus fixture query is not an automatic trigger or full provider validator.
WITH RECURSIVE details AS (
  SELECT assertion FROM qualification_claims UNION ALL SELECT assertion FROM timing_claims
  UNION ALL SELECT assertion FROM role_claims UNION ALL SELECT assertion FROM condition_claims
  UNION ALL SELECT assertion FROM compensation_claims UNION ALL SELECT assertion FROM location_claims
  UNION ALL SELECT assertion FROM programme_membership_claims UNION ALL SELECT assertion FROM identity_claims
), reach(origin, target) AS (
  SELECT assertion_id, supersedes_assertion_id FROM assertion_supersessions
  UNION
  SELECT r.origin, s.supersedes_assertion_id FROM reach r
  JOIN assertion_supersessions s ON s.assertion_id=r.target
), faults(code,id) AS (
  SELECT 'unsupported_assertion', a.assertion_id FROM assertions a WHERE NOT EXISTS
    (SELECT FROM assertion_support s WHERE s.assertion_id=a.assertion_id)
  UNION ALL
  SELECT CASE WHEN count(d.assertion)=0 THEN 'missing_detail' ELSE 'multiple_details' END, a.assertion_id
  FROM assertions a LEFT JOIN details d ON d.assertion=a.assertion_id
  GROUP BY a.assertion_id HAVING count(d.assertion)<>1
  UNION ALL SELECT 'assertion_cycle', origin FROM reach WHERE origin=target
  UNION ALL
  SELECT 'revision_order', newer.assertion_id FROM assertion_supersessions s
    JOIN assertions newer ON newer.assertion_id=s.assertion_id
    JOIN assertions older ON older.assertion_id=s.supersedes_assertion_id
  WHERE newer.record_order<=older.record_order OR newer.recorded_at<older.recorded_at
    OR newer.revision_reason IS NULL
  UNION ALL
  SELECT 'identity_subject', i.identity_claim_id FROM identity_claims i
    JOIN assertions a ON a.assertion_id=i.assertion WHERE a.about IS NULL
  UNION ALL
  SELECT 'membership_subject', m.programme_membership_claim_id FROM programme_membership_claims m
    JOIN assertions a ON a.assertion_id=m.assertion
    WHERE a.about IS NULL AND a.about_opportunity IS DISTINCT FROM m.opportunity
  UNION ALL
  SELECT 'unsupported_discovery', o.discovery_outcome_id FROM discovery_outcomes o
  WHERE NOT EXISTS (SELECT FROM discovery_outcome_support s WHERE s.discovery_outcome_id=o.discovery_outcome_id)
  UNION ALL
  SELECT 'document_payload_mismatch', d.document_version_id FROM document_versions d
  WHERE d.payload IS NOT NULL AND d.content_digest IS DISTINCT FROM d.payload
  UNION ALL
  SELECT 'link_locator_mismatch', l.link_occurrence_id FROM link_occurrences l
  JOIN evidence_locators e ON e.evidence_locator_id=l.locator WHERE l.document<>e.document
  UNION ALL
  SELECT 'run_decision_mismatch', r.acquisition_run_id FROM acquisition_runs r
  JOIN acquisition_decisions d ON d.acquisition_decision_id=r.scheduled_by
  WHERE d.plan<>r.plan OR d.kind<>'schedule' OR d.outcome<>'selected' OR d.decided_at>r.registered_at
  UNION ALL
  SELECT 'link_decision_run_mismatch', d.acquisition_decision_id FROM acquisition_decisions d
  JOIN acquisition_runs r ON r.acquisition_run_id=d.within_run WHERE d.plan<>r.plan
  UNION ALL
  SELECT 'attempt_decision_mismatch', f.fetch_attempt_id FROM fetch_attempts f
  JOIN acquisition_decisions d ON d.acquisition_decision_id=f.decision
  JOIN acquisition_runs r ON r.acquisition_run_id=f.run
  LEFT JOIN link_occurrences l ON l.link_occurrence_id=d.chosen_link
  WHERE d.plan<>r.plan OR d.outcome<>'selected' OR d.decided_at>f.reserved_at
    OR (d.kind='link_selection' AND (d.within_run IS DISTINCT FROM f.run OR
        (f.parent_attempt IS NULL AND l.destination IS DISTINCT FROM f.resource)))
    OR (d.kind='schedule' AND r.scheduled_by IS DISTINCT FROM d.acquisition_decision_id)
  UNION ALL
  SELECT 'capture_attempt_mismatch', c.captured_representation_id FROM captured_representations c
  JOIN fetch_attempts f ON f.fetch_attempt_id=c.origin_attempt
  WHERE f.run<>c.run OR f.resource<>c.resource
    OR (c.kind='http_body' AND (f.status_code=304 OR
           (c.completeness='complete' AND f.outcome<>'response')))
  UNION ALL
  SELECT 'revalidation_reference_mismatch', f.fetch_attempt_id FROM fetch_attempts f
  JOIN captured_representations c ON c.captured_representation_id=f.revalidated_representation
  WHERE f.resource<>c.resource OR f.variant_key IS DISTINCT FROM c.variant_key
    OR c.kind<>'http_body' OR c.completeness<>'complete'
    OR c.captured_at>=COALESCE(f.dispatched_at,f.reserved_at)
    OR (c.etag IS NULL AND c.last_modified IS NULL)
  UNION ALL
  SELECT 'coverage_capture_scope_mismatch', s.coverage_assessment_id
  FROM coverage_evidence_captures s
  JOIN coverage_assessments c ON c.coverage_assessment_id=s.coverage_assessment_id
  JOIN captured_representations e ON e.captured_representation_id=s.evidence_captures_captured_representation_id
  WHERE e.run<>c.run AND NOT EXISTS (SELECT FROM fetch_attempts f WHERE f.run=c.run AND f.revalidated_representation=e.captured_representation_id)
  UNION ALL
  SELECT 'coverage_attempt_scope_mismatch', s.coverage_assessment_id
  FROM coverage_evidence_attempts s
  JOIN coverage_assessments c ON c.coverage_assessment_id=s.coverage_assessment_id
  JOIN fetch_attempts f ON f.fetch_attempt_id=s.evidence_attempts_fetch_attempt_id
  WHERE f.run<>c.run
  UNION ALL
  SELECT 'coverage_revision_mismatch', c.coverage_assessment_id FROM coverage_assessments c
  JOIN coverage_assessments older ON older.coverage_assessment_id=c.supersedes
  WHERE c.run<>older.run OR c.scope_key<>older.scope_key OR c.scope_definition<>older.scope_definition
    OR c.recorded_at<=older.recorded_at
  UNION ALL
  SELECT 'absence_contract_mismatch', c.coverage_assessment_id FROM coverage_assessments c
  JOIN acquisition_runs r ON r.acquisition_run_id=c.run
  JOIN acquisition_plans p ON p.acquisition_plan_id=r.plan
  LEFT JOIN sources s ON s.id=c.source
  WHERE c.absence_safe AND (
      p.mode<>'enumeration' OR p.source IS DISTINCT FROM c.source
      OR c.scope_key IS DISTINCT FROM s.provider || ':' || lower(s.board) OR c.scope_key<>r.scope_key
      OR r.scope_key<>p.scope_key OR c.scope_definition<>r.scope_definition
      OR r.scope_definition<>p.scope_definition OR c.contract_revision<>p.contract_revision
      OR NOT (
        EXISTS (SELECT FROM coverage_evidence_captures ec
               JOIN captured_representations cr ON cr.captured_representation_id=ec.evidence_captures_captured_representation_id
               JOIN fetch_attempts f ON f.fetch_attempt_id=cr.origin_attempt
               WHERE ec.coverage_assessment_id=c.coverage_assessment_id AND cr.completeness='complete'
                 AND cr.kind='http_body' AND f.outcome='response' AND f.status_code BETWEEN 200 AND 299)
        OR EXISTS (SELECT FROM coverage_evidence_attempts ea
               JOIN fetch_attempts f ON f.fetch_attempt_id=ea.evidence_attempts_fetch_attempt_id
               WHERE ea.coverage_assessment_id=c.coverage_assessment_id
                 AND f.revalidated_representation IS NOT NULL)))
  UNION ALL
  SELECT 'unsupported_absence', o.observation_id FROM listing_observations o
  JOIN postings l ON l.posting_key=o.listing
  JOIN coverage_assessments c ON c.coverage_assessment_id=o.coverage_ref
  JOIN acquisition_runs r ON r.acquisition_run_id=o.run_ref
  WHERE o.outcome='absent_in_scope' AND
    (NOT c.absence_safe OR c.source IS DISTINCT FROM l.source_id OR r.publication_status<>'published'
     OR c.recorded_at>o.recorded_at OR r.result_recorded_at>o.recorded_at)

  UNION ALL
  SELECT 'retained_document_digest_mismatch', d.document_version_id
    FROM document_versions d JOIN posting_versions v ON v.id=d.retained_posting_version_id
    WHERE d.content_digest IS DISTINCT FROM v.evidence_sha256
  UNION ALL
  SELECT 'run_receipt_mismatch', r.acquisition_run_id
    FROM acquisition_runs r JOIN acquisition_plans p ON p.acquisition_plan_id=r.plan
    LEFT JOIN collection_runs c ON c.id=r.collection_run_id
    WHERE (p.mode='enumeration' AND (r.collection_run_id IS NULL OR r.source_id IS DISTINCT FROM p.source))
       OR (c.id IS NOT NULL AND (r.run_order IS DISTINCT FROM c.run_order
            OR r.scope_key IS DISTINCT FROM p.scope_key
            OR (r.publication_status='published') IS DISTINCT FROM (c.status='published')))
  UNION ALL
  SELECT 'absence_receipt_mismatch', c.coverage_assessment_id
    FROM coverage_assessments c JOIN acquisition_runs r ON r.acquisition_run_id=c.run
    LEFT JOIN collection_runs cr ON cr.id=r.collection_run_id
    WHERE c.absence_safe AND (cr.id IS NULL OR cr.status<>'published' OR NOT cr.absence_safe
         OR c.source IS DISTINCT FROM cr.source_id)
)
SELECT DISTINCT code,id FROM faults ORDER BY code,id
;
