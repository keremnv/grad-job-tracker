-- Disposable test helper (pg_temp, not migrated).
SET search_path=jobwatch,pg_catalog;
CREATE FUNCTION pg_temp.must_reject(stmt text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 EXECUTE stmt;
 RAISE EXCEPTION 'bad write accepted: %',stmt;
EXCEPTION WHEN check_violation OR foreign_key_violation OR unique_violation THEN NULL;
END $$;
SELECT pg_temp.must_reject($s$UPDATE assertions SET about_employer=1 WHERE assertion_id='grade'$s$);
SELECT pg_temp.must_reject($s$UPDATE assertions SET about_programme=NULL WHERE assertion_id='announce'$s$);
SELECT pg_temp.must_reject($s$UPDATE listing_observations SET seen_version='10000000-0000-4000-8000-000000000002' WHERE observation_id='obs3'$s$);
SELECT pg_temp.must_reject($s$UPDATE listing_observations SET source_id=2 WHERE observation_id='obs3'$s$);
SELECT pg_temp.must_reject($s$UPDATE listing_observations SET coverage_ref='a4' WHERE observation_id='obs3'$s$);
SELECT pg_temp.must_reject($s$UPDATE coverage_assessments SET absence_safe=true WHERE coverage_assessment_id='a5'$s$);
SELECT pg_temp.must_reject($s$UPDATE payloads SET stored_bytes='bad'::bytea$s$);
SELECT pg_temp.must_reject($s$UPDATE acquisition_runs SET source_id=2 WHERE acquisition_run_id='00000000-0000-4000-8000-000000000003'$s$);
SELECT pg_temp.must_reject($s$INSERT INTO qualification_claims(qualification_claim_id,assertion,modality,wording) VALUES ('dupe','grade','required','duplicate')$s$);
SELECT pg_temp.must_reject($s$UPDATE assertions SET record_order=1 WHERE assertion_id='grade'$s$);
SELECT pg_temp.must_reject($s$UPDATE document_versions SET payload=(SELECT sha256 FROM payloads LIMIT 1) WHERE document_version_id='dlegacy'$s$);
SELECT pg_temp.must_reject($s$UPDATE listing_observations SET seen_version=NULL WHERE observation_id='obs4'$s$);
