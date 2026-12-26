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
    print(f"Applied {len(migrations)} migrations; 12 rejection checks passed; evidence and activation boundary preserved.")
