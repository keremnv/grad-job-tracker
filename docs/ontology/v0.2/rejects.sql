-- Rejection of local malformed writes. This helper is created ONLY in the test cluster.
CREATE FUNCTION must_reject(stmt text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 EXECUTE stmt;
 RAISE EXCEPTION 'invalid statement accepted: %',stmt;
EXCEPTION WHEN check_violation OR foreign_key_violation OR unique_violation THEN
 NULL;
END $$;
SELECT must_reject($s$UPDATE "Assertion" SET about_programme=NULL WHERE assertion_id='announce'$s$);
SELECT must_reject($s$UPDATE "Assertion" SET about_programme='programme' WHERE assertion_id='deadline'$s$);
SELECT must_reject($s$UPDATE "Payload" SET stored_bytes='bad'::bytea$s$);
SELECT must_reject($s$UPDATE "Observation" SET seen_version='other-lv' WHERE observation_id='obs1'$s$);
SELECT must_reject($s$UPDATE "Observation" SET coverage_ref='a2' WHERE observation_id='obs1'$s$);
SELECT must_reject($s$UPDATE "CoverageAssessment" SET absence_safe=true WHERE coverage_assessment_id='a3'$s$);
SELECT must_reject($s$UPDATE "TimingClaim" SET earliest='2027-02-11' WHERE assertion='deadline'$s$);
SELECT must_reject($s$INSERT INTO "TimingClaim"(timing_claim_id,assertion,kind,wording) VALUES ('dupe','deadline','opens','duplicate')$s$);
SELECT must_reject($s$UPDATE "FetchAttempt" SET revalidated_representation='c1' WHERE fetch_attempt_id='f4'$s$);
SELECT must_reject($s$UPDATE "AcquisitionPlan" SET employer='emp' WHERE acquisition_plan_id='enum'$s$);
SELECT must_reject($s$INSERT INTO "IdentityClaim"(identity_claim_id,assertion,status) VALUES ('bad','deadline','candidate')$s$);
SELECT must_reject($s$UPDATE "Assertion" SET record_order=1 WHERE assertion_id='deadline'$s$);
SELECT must_reject($s$UPDATE "Observation" SET seen_version=NULL WHERE observation_id='obs1'$s$);
SELECT must_reject($s$UPDATE "Observation" SET coverage_ref=NULL WHERE observation_id='obs4'$s$);
