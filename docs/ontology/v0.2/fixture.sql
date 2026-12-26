-- Synthetic employer, programme announcement, discovery, enumeration and 304 replay.
SET TIME ZONE 'UTC';
INSERT INTO "Employer" VALUES ('emp','Example Engineering');
INSERT INTO "RecruitmentProgramme" VALUES ('programme','Engineering Graduate Programme');
INSERT INTO "RecruitmentOpportunity" VALUES ('intake','2027 intake');
INSERT INTO "Resource" VALUES ('home','https://example.invalid/careers','html'),
 ('board','https://example.invalid/jobs','ats'), ('other','https://other.invalid/jobs','ats');
INSERT INTO "Source" VALUES ('s','fixture','s-all','board','emp'),('other-s','fixture','other-all','other',NULL);
INSERT INTO "AcquisitionPlan"(acquisition_plan_id,plan_key,revision,mode,employer,scope_key,scope_definition,contract_revision,request_limit)
 VALUES ('explore','discovery','1','exploration','emp','emp-site','public site','discover-v1',10);
INSERT INTO "AcquisitionPlan"(acquisition_plan_id,plan_key,revision,mode,source,scope_key,scope_definition,contract_revision,cadence_seconds,peak_cadence_seconds)
 VALUES ('enum','enum-s','1','enumeration','s','s-all','all advertised records','ats-v1',86400,43200);
INSERT INTO "AcquisitionDecision"(acquisition_decision_id,plan,kind,outcome,reason,decided_at,recorded_at)
 VALUES ('schedule-ex','explore','schedule','selected','weekly discovery','2026-12-20 08:00+00','2026-12-20 08:00+00');
INSERT INTO "AcquisitionRun"(acquisition_run_id,plan,scheduled_by,scope_key,scope_definition,run_order,status,publication_status,registered_at,started_at,finished_at,result_recorded_at,termination_reason)
 VALUES ('exploration','explore','schedule-ex','emp-site','public site',1,'completed','not_applicable','2026-12-20 08:01+00','2026-12-20 08:02+00','2026-12-20 08:05+00','2026-12-20 08:06+00','budgeted search completed');
INSERT INTO "FetchAttempt"(fetch_attempt_id,run,resource,decision,purpose,method,requested_uri,variant_key,outcome,status_code,reserved_at,dispatched_at,finished_at,result_recorded_at)
 VALUES ('fhome','exploration','home','schedule-ex','seed','GET','https://example.invalid/careers','html','response',200,'2026-12-20 08:02+00','2026-12-20 08:02+00','2026-12-20 08:03+00','2026-12-20 08:03+00');
INSERT INTO "Payload"(sha256,byte_length,stored_bytes)
 SELECT encode(sha256(b),'hex'),octet_length(b),b FROM (VALUES
 (convert_to('<h1>Engineering Graduate Programme</h1><p>Applications open in January 2027</p><a href="https://example.invalid/jobs">Jobs</a>','UTF8')),
 (convert_to('{"jobs":[{"id":"7","title":"Graduate Engineer","deadline":"2027-02-10","qualification":"2:1 degree"}]}','UTF8')),
 (convert_to('{"jobs":[]}','UTF8'))) AS bytes(b);
INSERT INTO "CapturedRepresentation"(captured_representation_id,run,resource,origin_attempt,payload,kind,completeness,media_type,variant_key,captured_at,recorded_at)
 SELECT 'chome','exploration','home','fhome',sha256,'http_body','complete','text/html','html','2026-12-20 08:03+00','2026-12-20 08:03+00' FROM "Payload" WHERE convert_from(stored_bytes,'UTF8') LIKE '<h1>%';
INSERT INTO "DocumentVersion"(document_version_id,content_digest,representation,origin_capture,payload)
 SELECT 'dhome',payload,'raw HTML','chome',payload FROM "CapturedRepresentation" WHERE captured_representation_id='chome';
INSERT INTO "EvidenceLocator"(evidence_locator_id,document,field_path,exact_quote,path_scheme)
 VALUES ('elink','dhome','/a[1]','Jobs','dom'),('eopen','dhome','/p[1]','Applications open in January 2027','dom');
INSERT INTO "LinkOccurrence" VALUES ('link','dhome','elink','board','https://example.invalid/jobs','Jobs',0);
INSERT INTO "AcquisitionDecision"(acquisition_decision_id,plan,kind,outcome,within_run,chosen_link,reason,decided_at,recorded_at,remaining_requests,policy_parameters)
 VALUES ('follow','explore','link_selection','selected','exploration','link','Jev relevant recruitment destination','2026-12-20 08:03+00','2026-12-20 08:03+00',9,'fixture Jev score; not a real model call');
INSERT INTO "FetchAttempt"(fetch_attempt_id,run,resource,decision,purpose,method,requested_uri,variant_key,outcome,status_code,reserved_at,dispatched_at,finished_at,result_recorded_at)
 VALUES ('flink','exploration','board','follow','discovery','GET','https://example.invalid/jobs','public-json','response',200,'2026-12-20 08:04+00','2026-12-20 08:04+00','2026-12-20 08:05+00','2026-12-20 08:05+00');
INSERT INTO "CapturedRepresentation"(captured_representation_id,run,resource,origin_attempt,payload,kind,completeness,media_type,variant_key,captured_at,recorded_at)
 SELECT 'clink','exploration','board','flink',sha256,'http_body','complete','application/json','public-json','2026-12-20 08:05+00','2026-12-20 08:05+00' FROM "Payload" WHERE convert_from(stored_bytes,'UTF8') LIKE '%Graduate Engineer%';
INSERT INTO "DocumentVersion"(document_version_id,content_digest,representation,origin_capture,payload)
 SELECT 'dlink',payload,'raw JSON','clink',payload FROM "CapturedRepresentation" WHERE captured_representation_id='clink';
INSERT INTO "EvidenceLocator"(evidence_locator_id,document,field_path,exact_quote,path_scheme)
 VALUES ('eboard','dlink','/jobs/0/id','7','json-pointer');
INSERT INTO "Transformation" VALUES ('interpret','programmes and sources','1'),('extract','listing mapping','1'),('correct','review correction','1');
INSERT INTO "Execution" VALUES ('ex0','interpret','2026-12-20 08:06+00'),('ex1','extract','2026-12-20 09:06+00'),('ex2','correct','2026-12-21 12:00+00');
INSERT INTO "Execution_input_documents" VALUES ('ex0','dhome'),('ex0','dlink'),('ex2','dhome');
INSERT INTO "Execution_input_captures" VALUES ('ex0','chome'),('ex0','clink');
INSERT INTO "DiscoveryOutcome"(discovery_outcome_id,run,resource,decision,kind,status,source,produced_by,recorded_at)
 VALUES ('found-board','exploration','board','follow','verified_source','accepted','s','ex0','2026-12-20 08:06+00');
INSERT INTO "DiscoveryOutcome_support" VALUES ('found-board','elink'),('found-board','eboard');
INSERT INTO "Assertion"(assertion_id,about_programme,basis,produced_by,recorded_at,record_order)
 VALUES ('announce','programme','source_statement','ex0','2026-12-20 08:06+00',1);
INSERT INTO "TimingClaim"(timing_claim_id,assertion,kind,wording,precision_label,normalised_value)
 VALUES ('announce-time','announce','opens','Applications open in January 2027','month','2027-01');
INSERT INTO "Assertion_support" VALUES ('announce','eopen');

-- Four operational receipts: validated non-empty, not modified, insufficient, validated empty.
INSERT INTO "AcquisitionRun"(acquisition_run_id,plan,scope_key,scope_definition,run_order,status,publication_status,registered_at,started_at,finished_at,result_recorded_at,termination_reason)
 SELECT 'r'||i,'enum','s-all','all advertised records',i+1,'completed','published',
 t,t,t+interval '5 minutes',t+interval '6 minutes','completed'
 FROM (VALUES (1,'2026-12-20 09:00+00'::timestamptz),(2,'2026-12-20 21:00+00'),(3,'2026-12-21 09:00+00'),(4,'2026-12-21 21:00+00')) as v(i,t);
INSERT INTO "FetchAttempt"(fetch_attempt_id,run,resource,purpose,method,requested_uri,variant_key,outcome,status_code,reserved_at,dispatched_at,finished_at,result_recorded_at)
 SELECT 'f'||i,'r'||i,'board','enumerate','GET','https://example.invalid/jobs','public-json',
 CASE WHEN i=3 THEN 'transport_failure'::"FetchOutcome" ELSE 'response'::"FetchOutcome" END,
 CASE WHEN i=2 THEN 304 WHEN i=3 THEN NULL ELSE 200 END,
 registered_at,registered_at,finished_at,result_recorded_at
 FROM "AcquisitionRun" JOIN (VALUES (1),(2),(3),(4)) AS v(i) ON acquisition_run_id='r'||i;
INSERT INTO "CapturedRepresentation"(captured_representation_id,run,resource,origin_attempt,payload,kind,completeness,media_type,variant_key,etag,captured_at,recorded_at)
 SELECT 'c1','r1','board','f1',payload,'http_body','complete','application/json','public-json','"a"','2026-12-20 09:05+00','2026-12-20 09:06+00' FROM "CapturedRepresentation" WHERE captured_representation_id='clink';
UPDATE "FetchAttempt" SET revalidated_representation='c1',request_metadata='{"If-None-Match":"a"}' WHERE fetch_attempt_id='f2';
INSERT INTO "CapturedRepresentation"(captured_representation_id,run,resource,origin_attempt,payload,kind,completeness,media_type,variant_key,captured_at,recorded_at)
 SELECT 'c4','r4','board','f4',sha256,'http_body','complete','application/json','public-json','2026-12-21 21:05+00','2026-12-21 21:06+00' FROM "Payload" WHERE convert_from(stored_bytes,'UTF8')='{"jobs":[]}';
INSERT INTO "CoverageAssessment"(coverage_assessment_id,run,source,scope_key,scope_definition,contract_revision,capture_validity,enumeration,absence_safe,enumerated_members,basis,assessed_at,recorded_at)
 SELECT 'a'||i,'r'||i,'s','s-all','all advertised records','ats-v1',
 CASE WHEN i=3 THEN 'unavailable'::"CaptureValidity" ELSE 'valid'::"CaptureValidity" END,
 CASE WHEN i=3 THEN 'incomplete'::"EnumerationStatus" ELSE 'complete_under_contract'::"EnumerationStatus" END,
 i<>3,CASE WHEN i=4 THEN 0 WHEN i=3 THEN NULL ELSE 1 END,'synthetic provider validation',result_recorded_at,result_recorded_at
 FROM "AcquisitionRun" JOIN (VALUES (1),(2),(3),(4)) AS v(i) ON acquisition_run_id='r'||i;
INSERT INTO "CoverageAssessment_evidence_captures" VALUES ('a1','c1'),('a2','c1'),('a4','c4');
INSERT INTO "CoverageAssessment_evidence_attempts" VALUES ('a1','f1'),('a2','f2'),('a3','f3'),('a4','f4');
INSERT INTO "RecruitmentListing" VALUES ('job','s','7'),('other-job','other-s','7');
INSERT INTO "DocumentVersion"(document_version_id,content_digest,representation,origin_capture,payload)
 SELECT 'd1',payload,'raw JSON','c1',payload FROM "CapturedRepresentation" WHERE captured_representation_id='c1';
INSERT INTO "ListingVersion"(listing_version_id,listing,title) VALUES ('lv1','job','Graduate Engineer'),('other-lv','other-job','Other role');
INSERT INTO "ListingVersion_documents" VALUES ('lv1','d1');
INSERT INTO "Execution_input_documents" VALUES ('ex1','d1');
INSERT INTO "Execution_input_captures" VALUES ('ex1','c1');
INSERT INTO "EvidenceLocator"(evidence_locator_id,document,field_path,exact_quote,path_scheme)
 VALUES ('edeadline','d1','/jobs/0/deadline','2027-02-10','json-pointer'),
 ('equal','d1','/jobs/0/qualification','2:1 degree','json-pointer');
INSERT INTO "Assertion"(assertion_id,about,basis,produced_by,recorded_at,record_order)
 VALUES ('deadline','lv1','source_statement','ex1','2026-12-20 09:06+00',2),('qual','lv1','source_statement','ex1','2026-12-20 09:06+00',3);
INSERT INTO "TimingClaim"(timing_claim_id,assertion,kind,wording,earliest,latest,precision_label,normalised_value)
 VALUES ('deadline-time','deadline','closes','2027-02-10','2027-02-10','2027-02-10','day','2027-02-10');
INSERT INTO "QualificationClaim"(qualification_claim_id,assertion,modality,wording,classification_code)
 VALUES ('grad-qual','qual','required','2:1 degree','2:1');
INSERT INTO "Assertion_support" VALUES ('deadline','edeadline'),('qual','equal');
-- Revision adds a separate assertion rather than mutating history.
INSERT INTO "Assertion"(assertion_id,about_programme,basis,produced_by,recorded_at,record_order,revision_reason)
 VALUES ('announce-revised','programme','human_correction','ex2','2026-12-21 12:00+00',4,'Clarified precision label; same source text');
INSERT INTO "TimingClaim"(timing_claim_id,assertion,kind,wording,precision_label,normalised_value)
 VALUES ('announce-revised-time','announce-revised','opens','Applications open in January 2027','calendar_month','2027-01');
INSERT INTO "Assertion_support" VALUES ('announce-revised','eopen');
INSERT INTO "Assertion_supersedes" VALUES ('announce-revised','announce');
INSERT INTO "Observation"(observation_id,listing,window_ref,run_ref,outcome,coverage_ref,seen_version,observed_at,recorded_at)
 SELECT 'obs'||i,'job','window'||i,'r'||i,
 CASE WHEN i IN (1,2) THEN 'seen'::"Visibility" WHEN i=3 THEN 'inadequate_coverage'::"Visibility" ELSE 'absent_in_scope'::"Visibility" END,
 'a'||i,CASE WHEN i IN (1,2) THEN 'lv1' END,finished_at,result_recorded_at
 FROM "AcquisitionRun" JOIN (VALUES (1),(2),(3),(4)) AS v(i) ON acquisition_run_id='r'||i;
-- Historical and structural checks.
DO $$
DECLARE cutoff timestamptz; result text;
BEGIN
 FOR cutoff,result IN VALUES ('2026-12-20 08:15+00'::timestamptz,'announce'),
 ('2026-12-21 11:00+00'::timestamptz,'announce'),('2026-12-21 13:00+00'::timestamptz,'announce-revised')
 LOOP
 IF (SELECT a.assertion_id FROM "Assertion" a WHERE about_programme='programme' AND recorded_at<=cutoff AND NOT EXISTS
  (SELECT FROM "Assertion_supersedes" s JOIN "Assertion" n ON n.assertion_id=s."Assertion_assertion_id"
   WHERE s.supersedes_assertion_id=a.assertion_id AND n.recorded_at<=cutoff)) IS DISTINCT FROM result
 THEN RAISE EXCEPTION 'wrong historical programme assertion at %',cutoff; END IF;
 END LOOP;
 IF (SELECT count(*) FROM "Payload")<>3 OR (SELECT count(*) FROM "CapturedRepresentation")<>4 OR
    (SELECT count(*) FROM "Observation" WHERE outcome='seen' AND seen_version='lv1')<>2
 THEN RAISE EXCEPTION 'dedup/revalidation mismatch'; END IF;
 FOR cutoff,result IN VALUES ('2026-12-20 08:15+00'::timestamptz,NULL::text), ('2026-12-20 09:07+00'::timestamptz,'seen'),
 ('2026-12-20 21:07+00'::timestamptz,'seen'), ('2026-12-21 09:07+00'::timestamptz,'seen'),
 ('2026-12-21 21:07+00'::timestamptz,'absent_in_scope')
 LOOP
 IF (SELECT outcome::text FROM "Observation" WHERE listing='job' AND recorded_at<=cutoff
  AND outcome IN ('seen','absent_in_scope') ORDER BY recorded_at DESC LIMIT 1) IS DISTINCT FROM result
 THEN RAISE EXCEPTION 'incorrect last authoritative visibility at %',cutoff; END IF;
 END LOOP;
 IF (SELECT max(observed_at) FROM "Observation" WHERE listing='job' AND outcome='seen')<>'2026-12-20 21:05+00'::timestamptz
 THEN RAISE EXCEPTION 'wrong last positive observation'; END IF;
END $$;
