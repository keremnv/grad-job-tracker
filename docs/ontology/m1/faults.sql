SET search_path=jobwatch,pg_catalog;
DELETE FROM assertion_support WHERE assertion_id='grade';
UPDATE document_versions SET content_digest='wrong' WHERE document_version_id='dlegacy';
UPDATE acquisition_runs SET run_order=99 WHERE acquisition_run_id='00000000-0000-4000-8000-000000000003';
UPDATE collection_runs SET absence_safe=false WHERE id='00000000-0000-4000-8000-000000000006';
UPDATE fetch_attempts SET variant_key='wrong' WHERE fetch_attempt_id='f4';
INSERT INTO role_claims(role_claim_id,assertion,kind) VALUES ('bad','announce','graduate_role');
