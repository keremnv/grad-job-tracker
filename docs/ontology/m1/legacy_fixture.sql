-- Synthetic legacy state before 0016. Do not execute on an existing database.
SET search_path=jobwatch,pg_catalog;
SET jobwatch.actor='test:ontology-foundation';
BEGIN;
INSERT INTO employers(slug,name) VALUES ('example-engineering','Example Engineering');
INSERT INTO sources(provider,board,employer_id) VALUES ('greenhouse','example',1),('lever','other',1);
INSERT INTO collection_runs(id,source_id,mode,request_version,processing_revision,status,started_at,fetched_at,finished_at,
 source_records,vacancies,skipped_non_vacancies,absence_safe) VALUES
 ('00000000-0000-4000-8000-000000000001',1,'publish','gh-v1','pipeline-v1','published',
 '2026-12-20 08:00+00','2026-12-20 08:01+00','2026-12-20 08:02+00',1,1,0,true),
 ('00000000-0000-4000-8000-000000000002',2,'publish','lever-v1','pipeline-v1','published',
 '2026-12-20 08:00+00','2026-12-20 08:01+00','2026-12-20 08:02+00',1,1,0,false);
INSERT INTO postings(posting_key,source_id,provider,board,native_id,status,first_seen_at,first_seen_basis,last_seen_at,
 current_version_id,verdict,family,codes,rules_version,screening_basis,screened_at) VALUES
 ('greenhouse:example:7',1,'greenhouse','example','7','listed','2026-12-20 08:01+00','observed','2026-12-20 08:01+00',
 '10000000-0000-4000-8000-000000000001','review','software','{}','rules-v1','full','2026-12-20 08:02+00'),
 ('lever:other:7',2,'lever','other','7','listed','2026-12-20 08:01+00','observed','2026-12-20 08:01+00',
 '10000000-0000-4000-8000-000000000002','review','software','{}','rules-v1','full','2026-12-20 08:02+00');
INSERT INTO posting_versions(id,posting_key,source_id,origin,evidence,first_run_id,observed_at,normalizer_version,normalized_sha256,company,title,posting_url,location_text,description_text)
 SELECT p.current_version_id,p.posting_key,p.source_id,'collector',convert_to('{"id":"7","description":"A 2:1 degree"}','UTF8'),
 c.id,c.fetched_at,'normalizer-v2',repeat('a',64),'Example Engineering','Graduate Engineer',
 'https://example.invalid/jobs/'||p.source_id,'London','A 2:1 degree'
 FROM postings p JOIN collection_runs c ON c.source_id=p.source_id;
UPDATE postings SET last_seen_run_id=(SELECT id FROM collection_runs c WHERE c.source_id=postings.source_id);
INSERT INTO posting_events(posting_key,source_id,run_id,observed_at,category,kind,after_version_id)
 SELECT posting_key,source_id,last_seen_run_id,last_seen_at,'observation','first_seen',current_version_id FROM postings;
UPDATE sources SET last_published_run_id=(SELECT id FROM collection_runs c WHERE c.source_id=sources.id);
INSERT INTO verifications(posting_key,kind,checked_at,checked_by,url,wording,value,version_id)
 VALUES ('greenhouse:example:7','deadline','2026-12-20 08:03+00','owner','https://example.invalid/jobs/1','Apply by 10 February','2027-02-10','10000000-0000-4000-8000-000000000001');
INSERT INTO leads(lead_key,kind,employer_id,company,title,programme_key,cycle_year,cycle_wording,state,url,official,source_note,wording,checked_at,checked_by,details)
 VALUES ('programme:example:engineering:2027','programme',1,'Example Engineering','Engineering Programme','example-engineering',2027,'2027 intake',
 'announced_window','https://example.invalid/careers',true,'synthetic source','Applications open in January 2027','2026-12-20 08:03+00','owner','{"window":"January 2027"}');
COMMIT;
