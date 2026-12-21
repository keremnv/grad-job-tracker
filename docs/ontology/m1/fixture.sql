-- Physical M1 contract on top of a populated legacy v15. Synthetic only.
SET search_path=jobwatch,pg_catalog;
SET jobwatch.actor='test:ontology-foundation';
INSERT INTO resources VALUES ('board','https://example.invalid/jobs','ats'),('home','https://example.invalid/careers','html');
INSERT INTO source_entry_resources VALUES (1,'board');
INSERT INTO listing_version_application_urls VALUES ('10000000-0000-4000-8000-000000000001','https://example.invalid/apply/7');
INSERT INTO recruitment_programmes VALUES ('programme','Engineering Graduate Programme');
INSERT INTO recruitment_opportunities VALUES ('intake','2027 intake');
INSERT INTO acquisition_plans(acquisition_plan_id,plan_key,revision,mode,source,scope_key,scope_definition,contract_revision,cadence_seconds,peak_cadence_seconds)
 VALUES ('plan','enum-example','1','enumeration',1,'greenhouse:example','all advertised records','gh-v1',86400,43200);
INSERT INTO acquisition_plans(acquisition_plan_id,plan_key,revision,mode,employer,scope_key,scope_definition,contract_revision,request_limit)
 VALUES ('explore','discovery','1','exploration',1,'example-site','public site','discover-v1',10);
-- A later 200, 304, failed and valid empty enumeration. Register realistic
-- original collection receipts; the acquisition rows extend them, not replace.
INSERT INTO collection_runs(id,source_id,mode,request_version,processing_revision,status,started_at,fetched_at,finished_at,
 source_records,vacancies,skipped_non_vacancies,absence_safe,error)
 SELECT ('00000000-0000-4000-8000-00000000000'||i)::uuid,1,'publish','gh-v1','pipeline-v1',
 CASE WHEN i=5 THEN 'failed' ELSE 'published' END,t,CASE WHEN i<>5 THEN t+interval '1 minute' END,t+interval '2 minutes',
 CASE WHEN i=6 THEN 0 WHEN i=5 THEN NULL ELSE 1 END,CASE WHEN i=6 THEN 0 WHEN i=5 THEN NULL ELSE 1 END,
 CASE WHEN i=5 THEN NULL ELSE 0 END,i<>5,CASE WHEN i=5 THEN 'synthetic timeout' END
 FROM (VALUES (3,'2026-12-20 09:00+00'::timestamptz),(4,'2026-12-20 21:00+00'),(5,'2026-12-21 09:00+00'),(6,'2026-12-21 21:00+00')) v(i,t);
INSERT INTO acquisition_runs(acquisition_run_id,plan,scope_key,scope_definition,run_order,status,publication_status,registered_at,started_at,finished_at,result_recorded_at,termination_reason,collection_run_id,source_id)
 SELECT id::text,'plan','greenhouse:example','all advertised records',run_order,
 CASE WHEN status='failed' THEN 'failed'::ontology_acquisition_run_status ELSE 'completed' END,
 CASE WHEN status='failed' THEN 'failed'::ontology_publication_status ELSE 'published' END,
 started_at,started_at,finished_at,finished_at,status,id,source_id
 FROM collection_runs WHERE source_id=1 AND run_order>2;
INSERT INTO acquisition_runs(acquisition_run_id,plan,scope_key,scope_definition,status,publication_status,registered_at,started_at,finished_at,result_recorded_at,termination_reason)
 VALUES ('exp','explore','example-site','public site','completed','not_applicable','2026-12-19 08:00+00','2026-12-19 08:00+00','2026-12-19 08:01+00','2026-12-19 08:02+00','synthetic discovery');
INSERT INTO fetch_attempts(fetch_attempt_id,run,resource,purpose,method,requested_uri,variant_key,outcome,status_code,reserved_at,dispatched_at,finished_at,result_recorded_at)
 VALUES ('fhome','exp','home','seed','GET','https://example.invalid/careers','public-html','response',200,
 '2026-12-19 08:00+00','2026-12-19 08:00+00','2026-12-19 08:01+00','2026-12-19 08:02+00');
INSERT INTO fetch_attempts(fetch_attempt_id,run,resource,purpose,method,requested_uri,variant_key,outcome,status_code,reserved_at,dispatched_at,finished_at,result_recorded_at)
 SELECT 'f'||right(acquisition_run_id,1),acquisition_run_id,'board','enumerate','GET','https://example.invalid/jobs','public-json',
 CASE WHEN status='failed' THEN 'transport_failure'::ontology_fetch_outcome ELSE 'response' END,
 CASE WHEN status='failed' THEN NULL WHEN right(acquisition_run_id,1)='4' THEN 304 ELSE 200 END,
 registered_at,registered_at,finished_at,result_recorded_at FROM acquisition_runs WHERE plan='plan';
INSERT INTO payloads(sha256,byte_length,stored_bytes)
 SELECT encode(sha256(b),'hex'),octet_length(b),b FROM (VALUES
 (convert_to('<p>Applications open in January 2027</p>','UTF8')),
 (convert_to('{"jobs":[{"id":"7","description":"A 2:1 degree"}]}','UTF8')),
 (convert_to('{"jobs":[]}','UTF8'))) bytes(b);
INSERT INTO captured_representations(captured_representation_id,run,resource,origin_attempt,payload,kind,completeness,media_type,variant_key,etag,captured_at,recorded_at)
 SELECT 'c'||substr(fetch_attempt_id,2),run,resource,fetch_attempt_id,sha256,'http_body','complete',
 CASE WHEN resource='home' THEN 'text/html' ELSE 'application/json' END,variant_key,
 CASE WHEN fetch_attempt_id='f3' THEN '"a"' END,finished_at,result_recorded_at
 FROM fetch_attempts f CROSS JOIN payloads p WHERE
 (fetch_attempt_id='fhome' AND convert_from(stored_bytes,'UTF8') LIKE '<p>%') OR
 (fetch_attempt_id='f3' AND convert_from(stored_bytes,'UTF8') LIKE '%2:1%') OR
 (fetch_attempt_id='f6' AND convert_from(stored_bytes,'UTF8')='{"jobs":[]}');
UPDATE fetch_attempts SET revalidated_representation='c3',request_metadata='{"If-None-Match":"a"}' WHERE fetch_attempt_id='f4';
INSERT INTO coverage_assessments(coverage_assessment_id,run,source,scope_key,scope_definition,contract_revision,capture_validity,enumeration,absence_safe,enumerated_members,basis,assessed_at,recorded_at)
 SELECT 'a'||right(r.acquisition_run_id,1),r.acquisition_run_id,1,r.scope_key,r.scope_definition,'gh-v1',
 CASE WHEN c.status='failed' THEN 'unavailable'::ontology_capture_validity ELSE 'valid' END,
 CASE WHEN c.status='failed' THEN 'incomplete'::ontology_enumeration_status ELSE 'complete_under_contract' END,
 c.absence_safe,c.source_records,'synthetic validation',r.finished_at,r.result_recorded_at
 FROM acquisition_runs r JOIN collection_runs c ON c.id=r.collection_run_id;
INSERT INTO coverage_evidence_captures VALUES ('a3','c3'),('a4','c3'),('a6','c6');
INSERT INTO coverage_evidence_attempts VALUES ('a3','f3'),('a4','f4'),('a5','f5'),('a6','f6');
INSERT INTO document_versions(document_version_id,content_digest,representation,origin_capture,payload)
 SELECT 'dhome',payload,'raw HTML','chome',payload FROM captured_representations WHERE captured_representation_id='chome';
INSERT INTO document_versions(document_version_id,content_digest,representation,retained_posting_version_id)
 SELECT 'dlegacy',evidence_sha256,'retained parsed record',id FROM posting_versions WHERE posting_key='greenhouse:example:7';
INSERT INTO listing_version_documents VALUES ('10000000-0000-4000-8000-000000000001','dlegacy');
INSERT INTO evidence_locators(evidence_locator_id,document,field_path,exact_quote,path_scheme)
 VALUES ('eopen','dhome','/p[1]','Applications open in January 2027','dom'),('egrade','dlegacy','/description','A 2:1 degree','json-pointer');
INSERT INTO transformations VALUES ('interpret','announcement','1'),('extract','listing mapping','1');
INSERT INTO transformation_executions VALUES ('exec0','interpret','2026-12-19 08:02+00'),('exec1','extract','2026-12-20 09:02+00'),('exec2','interpret','2026-12-21 12:00+00');
INSERT INTO execution_input_documents VALUES ('exec0','dhome'),('exec1','dlegacy'),('exec2','dhome');
INSERT INTO execution_input_captures VALUES ('exec0','chome');
INSERT INTO assertions(assertion_id,about_programme,basis,produced_by,recorded_at,record_order)
 VALUES ('announce','programme','source_statement','exec0','2026-12-19 08:02+00',1);
INSERT INTO assertions(assertion_id,about,basis,produced_by,recorded_at,record_order)
 VALUES ('grade','10000000-0000-4000-8000-000000000001','system_interpretation','exec1','2026-12-20 09:02+00',2);
INSERT INTO assertions(assertion_id,about_programme,basis,produced_by,recorded_at,record_order,revision_reason)
 VALUES ('corrected','programme','human_correction','exec2','2026-12-21 12:00+00',3,'Clarified precision only');
INSERT INTO timing_claims(timing_claim_id,assertion,kind,wording,precision_label,normalised_value)
 VALUES ('opening','announce','opens','Applications open in January 2027','month','2027-01'),
 ('corrected-opening','corrected','opens','Applications open in January 2027','calendar_month','2027-01');
INSERT INTO qualification_claims(qualification_claim_id,assertion,modality,wording,classification_code)
 VALUES ('qualification','grade','required','A 2:1 degree','2:1');
INSERT INTO assertion_support VALUES ('announce','eopen'),('grade','egrade'),('corrected','eopen');
INSERT INTO assertion_supersessions VALUES ('corrected','announce');
INSERT INTO listing_observations(observation_id,listing,source_id,window_ref,run_ref,outcome,coverage_ref,seen_version,observed_at,recorded_at)
 SELECT 'obs'||right(r.acquisition_run_id,1),'greenhouse:example:7',1,'window-'||right(r.acquisition_run_id,1),r.acquisition_run_id,
 CASE WHEN a.coverage_assessment_id IN ('a3','a4') THEN 'seen'::ontology_visibility WHEN a.coverage_assessment_id='a5' THEN 'inadequate_coverage' ELSE 'absent_in_scope' END,
 a.coverage_assessment_id,CASE WHEN a.coverage_assessment_id IN ('a3','a4') THEN '10000000-0000-4000-8000-000000000001'::uuid END,r.finished_at,r.result_recorded_at
 FROM acquisition_runs r JOIN coverage_assessments a ON a.run=r.acquisition_run_id;
DO $$
DECLARE cutoff timestamptz; expected text;
BEGIN
 IF (SELECT count(*) FROM listing_observations WHERE outcome='seen')<>2 OR
    (SELECT count(DISTINCT seen_version) FROM listing_observations WHERE outcome='seen')<>1
 THEN RAISE EXCEPTION 'repeat sightings lost'; END IF;
 FOR cutoff,expected IN VALUES
 ('2026-12-19 08:03+00'::timestamptz,'announce'),('2026-12-21 13:00+00'::timestamptz,'corrected')
 LOOP
 IF (SELECT assertion_id FROM assertions a WHERE about_programme='programme' AND recorded_at<=cutoff AND NOT EXISTS
  (SELECT FROM assertion_supersessions s JOIN assertions n ON n.assertion_id=s.assertion_id WHERE s.supersedes_assertion_id=a.assertion_id AND n.recorded_at<=cutoff)) IS DISTINCT FROM expected
 THEN RAISE EXCEPTION 'assertion history wrong'; END IF;
 END LOOP;
 FOR cutoff,expected IN VALUES
 ('2026-12-20 08:03+00'::timestamptz,NULL::text), ('2026-12-20 09:03+00'::timestamptz,'seen'),
 ('2026-12-21 09:03+00'::timestamptz,'seen'),('2026-12-21 21:03+00'::timestamptz,'absent_in_scope')
 LOOP
 IF (SELECT outcome::text FROM listing_observations WHERE listing='greenhouse:example:7' AND recorded_at<=cutoff AND outcome IN ('seen','absent_in_scope') ORDER BY recorded_at DESC LIMIT 1) IS DISTINCT FROM expected
 THEN RAISE EXCEPTION 'visibility history wrong'; END IF;
 END LOOP;
END $$;
