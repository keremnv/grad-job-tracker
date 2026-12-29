-- Diagnostic query for the small, complete C4 snapshot. No writes.
WITH RECURSIVE details AS (
  SELECT assertion FROM "QualificationClaim" UNION ALL SELECT assertion FROM "TimingClaim"
  UNION ALL SELECT assertion FROM "RoleClaim" UNION ALL SELECT assertion FROM "ConditionClaim"
  UNION ALL SELECT assertion FROM "CompensationClaim" UNION ALL SELECT assertion FROM "LocationClaim"
  UNION ALL SELECT assertion FROM "ProgrammeMembershipClaim" UNION ALL SELECT assertion FROM "IdentityClaim"
), reach(origin, target) AS (
  SELECT "Assertion_assertion_id", supersedes_assertion_id FROM "Assertion_supersedes"
  UNION
  SELECT r.origin, s.supersedes_assertion_id FROM reach r
  JOIN "Assertion_supersedes" s ON s."Assertion_assertion_id"=r.target
), faults(code,id) AS (
  SELECT 'unsupported', assertion_id FROM "Assertion" a WHERE NOT EXISTS
    (SELECT FROM "Assertion_support" s WHERE s."Assertion_assertion_id"=a.assertion_id)
  UNION ALL
  SELECT CASE WHEN count(d.assertion)=0 THEN 'missing_detail' ELSE 'multiple_details' END, a.assertion_id
  FROM "Assertion" a LEFT JOIN details d ON d.assertion=a.assertion_id
  GROUP BY a.assertion_id HAVING count(d.assertion)<>1
  UNION ALL
  SELECT 'invalid_span', evidence_locator_id FROM "EvidenceLocator"
  WHERE (start_offset IS NULL)<>(end_offset IS NULL) OR start_offset<0 OR end_offset<=start_offset
     OR (start_offset IS NOT NULL AND offset_unit IS NULL)
  UNION ALL
  SELECT 'cycle', origin FROM reach WHERE origin=target
  UNION ALL
  SELECT 'reversed_dates', timing_claim_id FROM "TimingClaim" WHERE earliest>latest
)
SELECT code,id FROM faults ORDER BY code,id
