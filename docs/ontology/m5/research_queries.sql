-- Example bound SQL for the existing read service after optional approved grants.
-- Parameters shown in psycopg named style; user-supplied date/time bounds are
-- explicit. Never treat historical evidence_time as world effective time.

-- All retained versions of a listing before a cutoff. Do NOT claim the latest
-- retained version was continuously active or a missing one closed.
SELECT version_id, posting_key, title, location_text, origin, evidence_time,
       evidence_time_basis, evidence_sha256
FROM jobwatch.research_version_history
WHERE posting_key=%(posting_key)s AND evidence_time<=%(evidence_cutoff)s
ORDER BY evidence_time DESC,version_id;

-- Interpretations recorded by a chosen cutoff of those versions; preserve all
-- conflicts that have not been explicitly superseded at that cutoff.
SELECT c.*
FROM jobwatch.research_listing_claims c
WHERE c.posting_key=%(posting_key)s
  AND c.evidence_time<=%(evidence_cutoff)s AND c.recorded_at<=%(interpretation_cutoff)s
  AND NOT EXISTS (
    SELECT 1 FROM jobwatch.research_claim_supersessions s
    JOIN jobwatch.research_listing_claims newer ON newer.assertion_id=s.replacement_assertion
    WHERE s.superseded_assertion=c.assertion_id
      AND newer.evidence_time<=%(evidence_cutoff)s
      AND newer.recorded_at<=%(interpretation_cutoff)s)
ORDER BY c.recorded_at,c.record_order;

-- Evidence support for a particular returned assertion. Pass version_id to
-- inspect_evidence(posting_key, version_id), then resolve the JSON pointer
-- against the exact retained object; offsets belong to the projected document.
SELECT * FROM jobwatch.research_claim_support WHERE assertion_id=%(assertion_id)s;

-- Per-family extraction coverage (candidate count is not a negative claim).
SELECT v.provider,v.origin,count(DISTINCT v.version_id) AS versions,
       count(DISTINCT q.version_id) AS qualification_analysed,
       count(DISTINCT t.version_id) AS timing_analysed
FROM jobwatch.research_version_history v
LEFT JOIN jobwatch.research_listing_analysis q ON q.version_id=v.version_id AND q.family='qualification'
LEFT JOIN jobwatch.research_listing_analysis t ON t.version_id=v.version_id AND t.family='timing'
GROUP BY 1,2 ORDER BY 1,2;

-- Request only a specific envelope for unresolved and competing candidates.
SELECT family,transformation_revision,executed_at,envelope_json
FROM jobwatch.research_analysis_envelopes
WHERE artifact_id=%(artifact_id)s;

-- Positive and absence-qualified M2 observations with real observation/record
-- times. Legacy gaps stay gaps.
SELECT * FROM jobwatch.research_listing_observations
WHERE posting_key=%(posting_key)s AND recorded_at<=%(interpretation_cutoff)s
ORDER BY recorded_at;
