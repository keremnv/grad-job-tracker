"""M6a migration and SQL contract rehearsal, no server or database URL.

Run on a disposable local PostgreSQL installation. PG16 partial mode omits
only 0004 (requires vector 0.8.7) and 0014 (PG17 SET EXPRESSION).
The full PG17 Docker qualification remains authoritative.
"""
import argparse
import os
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
parser = argparse.ArgumentParser()
parser.add_argument("--pg-bin", type=Path, required=True)
parser.add_argument("--partial-pg16", action="store_true")
args = parser.parse_args()
env = {k: v for k, v in os.environ.items() if not k.startswith(("PG", "JOBWATCH_"))}
with tempfile.TemporaryDirectory(prefix="gjw-m6-") as tmp:
    data = Path(tmp) / "data"

    def cmd(name, *params, **kwargs):
        return subprocess.run([str(args.pg_bin.resolve()/name), *map(str,params)],
                              env=env, text=True, check=True, **kwargs)

    cmd("initdb", "-D", data, "--locale=C", "-E", "UTF8", "-U", "postgres",
        "--auth-local=trust", "--auth-host=reject", stdout=subprocess.DEVNULL)

    def sql(statement, role="jobwatch_migrator", expected=None):
        script = f"SET ROLE {role};\nSET search_path=jobwatch,pg_catalog;\n{statement}"
        script = "\n".join(line for line in script.splitlines() if line.strip()) + "\n\n"
        p = cmd("postgres", "--single", "-j", "-D", data, "postgres", input=script,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        failures = re.findall(r"(?:ERROR|FATAL|PANIC):[^\n]*",p.stdout)
        if expected:
            assert len(failures)==1 and expected in failures[0], (expected,failures,p.stdout)
        elif failures:
            raise RuntimeError(str(failures))

    roles = ("jobwatch_migrator","jobwatch_collector","jobwatch_owner","jobwatch_chat_readonly",
             "jobwatch_embedding_writer","jobwatch_agent_readonly","jobwatch_agent_owner",
             "jobwatch_calendar_reader","jobwatch_agent_evidence")
    sql(" ".join("CREATE ROLE "+r+" LOGIN;" for r in roles) +
        " GRANT CREATE ON DATABASE postgres TO jobwatch_migrator;", role="postgres")
    if not args.partial_pg16:
        sql("CREATE EXTENSION vector WITH SCHEMA public VERSION '0.8.7';",role="postgres")
    sql("CREATE SCHEMA jobwatch; REVOKE ALL ON SCHEMA jobwatch FROM PUBLIC;")
    migrations = []
    for path in sorted((ROOT/"src/jobwatch/postgres/migrations").glob("*.sql")):
        if args.partial_pg16 and path.name.startswith(("0004_","0014_")):
            continue
        sql("BEGIN;\n"+path.read_text()+"\nCOMMIT;")
        migrations.append(path.name)

    sql("""BEGIN;
      SELECT set_config('jobwatch.actor','fixture:m6a',true);
      INSERT INTO employers(slug,name) VALUES ('test','Test');
    COMMIT;""",role="jobwatch_owner")
    sql("""BEGIN;
      INSERT INTO resources(resource_id,uri,resource_kind) VALUES ('s','https://example.org/data','registration_source');
      INSERT INTO payloads(sha256,byte_length,stored_bytes)
        SELECT encode(sha256(b),'hex'),octet_length(b),b FROM (SELECT convert_to('{"CompanyNumber":"00123456","EmployerName":"Test"}','UTF8') b) x;
      INSERT INTO transformations VALUES ('t','fixture','v1');
      INSERT INTO transformation_executions VALUES ('e','t',clock_timestamp());
      INSERT INTO document_versions(document_version_id,content_digest,representation,payload,produced_by)
        SELECT 'd',sha256,'employer_registration_projection',sha256,'e' FROM payloads;
      INSERT INTO evidence_locators(evidence_locator_id,document,field_path,exact_quote,path_scheme)
        VALUES ('name','d','/EmployerName','Test','json_pointer'),
               ('number','d','/CompanyNumber','00123456','json_pointer');
      INSERT INTO employer_registrations(registration_id,source_kind,resource,snapshot_sha256,row_locator,
        projection,produced_by,name_locator,name,name_key,identifier_namespace,identifier_value,identifier_locator,
        uk_posting,early_career_title,observed_at,submitted_by)
        VALUES (repeat('a',64),'gender_pay_gap','s',repeat('b',64),'record:1','d','e','name','Test','test',
                'uk.companies_house','00123456','number',false,false,'2026-10-23T12:00:00Z','fixture:m6a');
    COMMIT;""",role="jobwatch_collector")
    sql("INSERT INTO employer_registration_reviews(registration,employer,status,reason,reviewed_by) VALUES (repeat('a',64),1,'accepted','fixture','fixture:m6a');",
        role="jobwatch_owner")
    sql("""BEGIN;
      INSERT INTO transformation_executions VALUES ('id-exec','t',clock_timestamp());
      INSERT INTO assertions(assertion_id,about_employer,basis,produced_by,recorded_at,record_order)
      VALUES ('a',1,'system_interpretation','id-exec',clock_timestamp(),1);
      INSERT INTO employer_identifier_claims VALUES ('c','a','uk.companies_house','00123456','candidate',1);
      INSERT INTO assertion_support VALUES ('a','number');
    COMMIT;""",role="jobwatch_collector")
    sql("UPDATE employer_registrations SET name='Changed'",role="jobwatch_collector",expected="permission denied")
    sql("DELETE FROM employer_registrations",role="jobwatch_owner",expected="permission denied")
    sql("INSERT INTO employer_registration_reviews(registration,status,reason,reviewed_by) VALUES (repeat('a',64),'disputed','fixture','fixture');",
        role="jobwatch_collector",expected="permission denied")
    sql("GRANT USAGE ON SCHEMA jobwatch TO jobwatch_chat_readonly;")
    sql("SELECT * FROM jobwatch.employer_registrations;",role="jobwatch_chat_readonly",expected="permission denied")
    sql("INSERT INTO employer_registration_reviews(registration,status,reason,reviewed_by) VALUES (repeat('a',64),'accepted','fixture','fixture');",
        role="jobwatch_owner",expected="violates check constraint")
    sql("""INSERT INTO assertions(assertion_id,about_employer,basis,produced_by,recorded_at,record_order)
           VALUES ('wrong',1,'system_interpretation','id-exec',clock_timestamp(),2);
           INSERT INTO employer_identifier_claims VALUES ('wrong','wrong','uk.companies_house','XXXXXXXX','candidate',1);""",
        role="jobwatch_collector",expected="identifier claim must match reviewed registration")
    sql("""DO $$ BEGIN
      IF (SELECT count(*) FROM employer_registrations)<>1 OR (SELECT count(*) FROM employer_identifier_claims)<>1
        OR (SELECT count(*) FROM employers)<>1 OR (SELECT count(*) FROM sources)<>0
        OR (SELECT count(*) FROM discovered_boards)<>0 OR (SELECT count(*) FROM captured_representations)<>0 THEN
        RAISE EXCEPTION 'unexpected changes';
      END IF;
    END $$;""")
    sql("""INSERT INTO discovered_boards(board_key,provider,board,region,directory_sources)
      VALUES ('workday:acme.wd3.site','workday','acme.wd3.Site','global',ARRAY['fixture']),
             ('smartrecruiters:acme','smartrecruiters','Acme','global',ARRAY['fixture']);
      INSERT INTO employer_registration_board_links(registration,board_key,routing_policy)
        VALUES (repeat('a',64),'workday:acme.wd3.site','fixture');
    """,role="jobwatch_collector")
    sql("UPDATE employer_registration_board_links SET routing_policy='changed'",role="jobwatch_collector",expected="permission denied")
    sql("DELETE FROM employer_registration_board_links",role="jobwatch_owner",expected="permission denied")
    sql("SELECT * FROM employer_registration_board_links",role="jobwatch_chat_readonly",expected="permission denied")
    sql("INSERT INTO discovered_boards(board_key,provider,board,region,directory_sources) VALUES ('workday:bad','workday','bad','global',ARRAY['fixture']);",
        role="jobwatch_collector",expected="violates check constraint")
    sql("INSERT INTO discovered_boards(board_key,provider,board,region,directory_sources) VALUES ('smartrecruiters:eubad','smartrecruiters','eubad','eu',ARRAY['fixture']);",
        role="jobwatch_collector",expected="violates check constraint")
    sql("BEGIN; SELECT set_config('jobwatch.actor','fixture:m6b',true); INSERT INTO sources(provider,board,region) VALUES ('smartrecruiters','Acme','global'); COMMIT;",role="jobwatch_owner")
    sql("BEGIN; SELECT set_config('jobwatch.actor','fixture:m6b',true); INSERT INTO sources(provider,board,region) VALUES ('smartrecruiters','Other','eu'); COMMIT;",role="jobwatch_owner",expected="violates check constraint")
    sql("""BEGIN;
      INSERT INTO acquisition_plans(acquisition_plan_id,plan_key,revision,mode,employer,scope_key,scope_definition,contract_revision,request_limit,byte_limit,time_limit_ms,decision_budget_usd)
        VALUES ('crawl-plan','employer:1','fixture','exploration',1,'employer:1','{}','fixture',4,1000,1000,0.01);
      INSERT INTO acquisition_runs(acquisition_run_id,plan,scope_key,scope_definition,status,publication_status,registered_at,started_at)
        VALUES ('crawl-run','crawl-plan','employer:1','{}','running','pending',clock_timestamp(),clock_timestamp());
      INSERT INTO resources(resource_id,uri,resource_kind) VALUES ('web','https://example.org/','web_resource'),('ats','https://jobs.smartrecruiters.com/Test','web_resource');
      INSERT INTO fetch_attempts(fetch_attempt_id,run,resource,purpose,method,requested_uri,outcome,reserved_at)
        VALUES ('page','crawl-run','web','page','GET','https://example.org/','reserved',clock_timestamp());
      INSERT INTO payloads(sha256,byte_length,stored_bytes)
        SELECT encode(sha256(b),'hex'),octet_length(b),b FROM (SELECT convert_to('<a href="https://jobs.smartrecruiters.com/Test">Apply</a>','UTF8') b) x;
      INSERT INTO captured_representations(captured_representation_id,run,resource,origin_attempt,payload,kind,completeness,captured_at,recorded_at)
        SELECT 'page-capture','crawl-run','web','page',sha256,'http_body','complete',clock_timestamp(),clock_timestamp()
        FROM payloads WHERE stored_bytes=convert_to('<a href="https://jobs.smartrecruiters.com/Test">Apply</a>','UTF8');
      UPDATE fetch_attempts SET outcome='response',status_code=200,bytes_received=55,dispatched_at=reserved_at,finished_at=clock_timestamp(),result_recorded_at=clock_timestamp()
        WHERE fetch_attempt_id='page';
      INSERT INTO transformation_executions VALUES ('crawl-exec','t',clock_timestamp());
      INSERT INTO execution_input_captures VALUES ('crawl-exec','page-capture');
      INSERT INTO document_versions(document_version_id,content_digest,representation,origin_capture,payload,produced_by)
        SELECT 'crawl-doc',payload,'html','page-capture',payload,'crawl-exec' FROM captured_representations WHERE captured_representation_id='page-capture';
      INSERT INTO evidence_locators(evidence_locator_id,document,field_path,exact_quote,path_scheme)
        VALUES ('crawl-link-loc','crawl-doc','0','<a href="https://jobs.smartrecruiters.com/Test">','html_anchor_ordinal');
      INSERT INTO link_occurrences VALUES ('crawl-link','crawl-doc','crawl-link-loc','ats','https://jobs.smartrecruiters.com/Test','Apply',0);
      INSERT INTO acquisition_decisions(acquisition_decision_id,plan,kind,outcome,within_run,eligible_candidates_ref,reason,decided_at,recorded_at)
        VALUES ('crawl-batch','crawl-plan','link_selection','deferred','crawl-run','[]','fixture',clock_timestamp(),clock_timestamp());
      INSERT INTO discovery_outcomes(discovery_outcome_id,run,resource,kind,status,produced_by,recorded_at,employer)
        VALUES ('candidate','crawl-run','ats','candidate_source','candidate','crawl-exec',clock_timestamp(),1);
      INSERT INTO discovery_outcome_support VALUES ('candidate','crawl-link-loc');
      SELECT status,publication_status FROM acquisition_runs WHERE acquisition_run_id='crawl-run' FOR UPDATE;
      INSERT INTO coverage_assessments(coverage_assessment_id,run,scope_key,scope_definition,contract_revision,
        capture_validity,enumeration,absence_safe,basis,assessed_at,recorded_at)
        VALUES ('crawl-coverage','crawl-run','employer:1','{}','fixture','valid','not_applicable',false,'focused exploration',clock_timestamp(),clock_timestamp());
      INSERT INTO coverage_evidence_attempts VALUES ('crawl-coverage','page');
      INSERT INTO coverage_evidence_captures VALUES ('crawl-coverage','page-capture');
      UPDATE acquisition_runs SET status='completed',publication_status='not_published',finished_at=clock_timestamp(),
        result_recorded_at=clock_timestamp(),termination_reason='frontier_exhausted' WHERE acquisition_run_id='crawl-run';
    COMMIT;""",role="jobwatch_collector")
    sql("UPDATE acquisition_decisions SET reason='changed';",role="jobwatch_collector",expected="permission denied")
    sql("DELETE FROM discovery_outcomes;",role="jobwatch_collector",expected="permission denied")
    sql("SELECT * FROM discovery_outcomes;",role="jobwatch_chat_readonly",expected="permission denied")
    sql("""DO $$ BEGIN
      IF (SELECT count(*) FROM discovery_outcomes)<>1 OR (SELECT count(*) FROM discovery_outcome_support)<>1
        OR (SELECT count(*) FROM postings)<>0 OR (SELECT count(*) FROM sources)<>1
        OR (SELECT count(*) FROM discovered_boards)<>2 OR (SELECT count(*) FROM coverage_assessments WHERE absence_safe)<>0
      THEN RAISE EXCEPTION 'unexpected crawler publication'; END IF; END $$;""")
    print(f"Applied {len(migrations)} migrations; 15 rejection checks passed; evidence and activation boundary preserved.")
