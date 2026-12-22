"""Disposable, non-network M4 migration/privilege rehearsal. No database URL."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
MIGRATIONS=ROOT/'src/jobwatch/postgres/migrations'
parser=argparse.ArgumentParser()
parser.add_argument('--pg-bin',type=Path,required=True)
parser.add_argument('--partial-pg16',action='store_true')
args=parser.parse_args()
env={k:v for k,v in os.environ.items() if not k.startswith('PG')}
with tempfile.TemporaryDirectory(prefix='gjw-m5-') as tmp:
    data=Path(tmp)/'data'
    def cmd(name,*params,**kwargs):
        return subprocess.run([str(args.pg_bin/name),*map(str,params)],env=env,text=True,check=True,**kwargs)
    cmd('initdb','-D',data,'--locale=C','-E','UTF8','-U','postgres','--auth-local=trust','--auth-host=reject',
        stdout=subprocess.DEVNULL)
    def sql(statement,role='jobwatch_migrator',expected=None):
        script='SET ROLE '+role+';\nSET search_path=jobwatch,pg_catalog;\n'+statement
        script='\n'.join(line for line in script.splitlines() if line.strip())+'\n\n'
        p=cmd('postgres','--single','-j','-D',data,'postgres',input=script,
              stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        failures=re.findall(r'(?:ERROR|FATAL|PANIC):[^\n]*',p.stdout)
        if expected:
            assert len(failures)==1 and expected in failures[0], (expected,failures)
        elif failures:
            raise RuntimeError(str(failures))
        return p.stdout
    roles=('jobwatch_migrator','jobwatch_collector','jobwatch_owner','jobwatch_chat_readonly',
           'jobwatch_embedding_writer','jobwatch_agent_readonly','jobwatch_agent_owner',
           'jobwatch_calendar_reader','jobwatch_agent_evidence')
    sql(' '.join('CREATE ROLE '+r+' LOGIN;' for r in roles)+
        ' GRANT CREATE ON DATABASE postgres TO jobwatch_migrator;',role='postgres')
    if not args.partial_pg16:
        sql("CREATE EXTENSION vector WITH SCHEMA public VERSION '0.8.7';",role='postgres')
    sql('CREATE SCHEMA jobwatch; REVOKE ALL ON SCHEMA jobwatch FROM PUBLIC;')
    migrations=[]
    for m in sorted(MIGRATIONS.glob('*.sql')):
        if args.partial_pg16 and m.name.startswith(('0004_','0014_')):
            continue
        if m.name.startswith('0020_'):
            m5=m
            continue
        if m.name.startswith('0019_'):
            m4=m
            continue
        if m.name.startswith('0017_'):
            # Populate an M1 fixture *before* the M2 guard is installed.
            sql((HERE.parent/'m1/legacy_fixture.sql').read_text())
            sql((HERE.parent/'m1/fixture.sql').read_text())
        sql('BEGIN;\n'+m.read_text()+'\nCOMMIT;')
        migrations.append(m.name)
    sql("""BEGIN;
          SELECT set_config('jobwatch.actor','test:m3-sql',true);
          INSERT INTO transformations VALUES ('m3-transform','projection','test-v1'),('m3-mapping','qualification','test-v1');
          INSERT INTO transformation_executions VALUES
             (repeat('a',64),'m3-transform',clock_timestamp()),(repeat('b',64),'m3-mapping',clock_timestamp());
          INSERT INTO payloads(sha256,byte_length,stored_bytes)
             SELECT encode(sha256(b),'hex'),octet_length(b),b FROM
             (VALUES (convert_to('Required: 2:1','UTF8')),(convert_to('{"candidates":[],"unresolved":[]}','UTF8'))) x(b)
             ON CONFLICT DO NOTHING;
          INSERT INTO document_versions(document_version_id,content_digest,representation,payload,produced_by)
             SELECT 'm3-projection',sha256,'projected_text',sha256,repeat('a',64)
             FROM payloads WHERE stored_bytes=convert_to('Required: 2:1','UTF8');
          INSERT INTO document_derivations VALUES ('m3-projection','dlegacy');
          INSERT INTO execution_input_documents VALUES (repeat('a',64),'dlegacy'),(repeat('b',64),'m3-projection');
          INSERT INTO execution_reference_versions VALUES (repeat('b',64),'grade_codes:test');
          INSERT INTO listing_version_documents VALUES ('10000000-0000-4000-8000-000000000001','m3-projection');
          INSERT INTO evidence_locators(evidence_locator_id,document,field_path,path_scheme)
              VALUES ('m3-field','dlegacy','/description','json_pointer');
          INSERT INTO evidence_locators(evidence_locator_id,document,exact_quote,start_offset,end_offset,offset_unit,source_locator)
              VALUES ('m3-span','m3-projection','Required: 2:1',0,13,'unicode_codepoint','m3-field');
          INSERT INTO assertions(assertion_id,about,basis,produced_by,recorded_at,record_order)
              VALUES ('m3-claim','10000000-0000-4000-8000-000000000001','system_interpretation',repeat('b',64),clock_timestamp(),4);
          INSERT INTO qualification_claims(qualification_claim_id,assertion,modality,wording,classification_code)
              VALUES ('m3-q','m3-claim','required','Required: 2:1','UK_2_1');
          INSERT INTO assertion_support VALUES ('m3-claim','m3-span');
          INSERT INTO analysis_artifacts(artifact_id,execution,listing_version,input_manifest,output)
              SELECT repeat('a',64),repeat('a',64),'10000000-0000-4000-8000-000000000001','{}',sha256
              FROM payloads WHERE stored_bytes=convert_to('Required: 2:1','UTF8');
          INSERT INTO analysis_artifacts(artifact_id,execution,listing_version,input_manifest,output)
              SELECT repeat('b',64),repeat('b',64),'10000000-0000-4000-8000-000000000001',
              jsonb_build_object('projection',jsonb_build_object('artifact',repeat('a',64))),sha256
              FROM payloads WHERE stored_bytes=convert_to('{"candidates":[],"unresolved":[]}','UTF8');
          INSERT INTO analysis_artifact_inputs VALUES (repeat('b',64),repeat('a',64));
          INSERT INTO analysis_failures VALUES ('m3-failure','10000000-0000-4000-8000-000000000001',
              'qualification',repeat('c',64),'test_failure',clock_timestamp());
          COMMIT;""",role='jobwatch_collector')
    for statement,role,error in [
        ("UPDATE analysis_artifacts SET output=output;",'jobwatch_collector','permission denied'),
        ("DELETE FROM analysis_failures;",'jobwatch_collector','permission denied'),
        ("UPDATE assertions SET scope_text=scope_text;",'jobwatch_collector','permission denied'),
        ("INSERT INTO analysis_artifact_inputs VALUES (repeat('a',64),repeat('a',64));",'jobwatch_collector','check constraint'),
        ("INSERT INTO analysis_artifact_inputs VALUES (repeat('a',64),repeat('c',64));",'jobwatch_collector','foreign key constraint'),
        ("DELETE FROM analysis_artifact_inputs;",'jobwatch_owner','permission denied'),
        ("SELECT * FROM jobwatch.analysis_artifacts;",'jobwatch_chat_readonly','permission denied'),
    ]:
        sql(statement,role,expected=error)
    sql('BEGIN;\n'+m4.read_text()+'\nCOMMIT;')
    migrations.append(m4.name)
    # Real local collector-role writes on two existing listing-version subjects.
    sql("""BEGIN;
          SELECT set_config('jobwatch.actor','test:m4-sql',true);
          INSERT INTO transformations VALUES ('m4-block','candidate_set','test-v1'),('m4-match','deterministic_assessment','test-v1');
          INSERT INTO transformation_executions VALUES
            (repeat('d',64),'m4-block',clock_timestamp()),(repeat('e',64),'m4-match',clock_timestamp());
          INSERT INTO analysis_artifacts(artifact_id,execution,listing_version,input_manifest,output)
             SELECT repeat('d',64),repeat('d',64),'10000000-0000-4000-8000-000000000001','{}',sha256
             FROM payloads WHERE stored_bytes=convert_to('Required: 2:1','UTF8');
          INSERT INTO analysis_artifact_population
             SELECT repeat('d',64),id FROM posting_versions WHERE id<>'10000000-0000-4000-8000-000000000001';
          INSERT INTO analysis_artifacts(artifact_id,execution,listing_version,input_manifest,output,comparison_version)
             SELECT repeat('e',64),repeat('e',64),min(id::text)::uuid,'{}',
              (SELECT sha256 FROM payloads WHERE stored_bytes=convert_to('Required: 2:1','UTF8')),
              max(id::text)::uuid FROM posting_versions;
          INSERT INTO analysis_artifact_inputs VALUES (repeat('e',64),repeat('a',64)),(repeat('e',64),repeat('b',64));
          COMMIT;""",role='jobwatch_collector')
    # Populate migration 0019 only after M3 fixtures exist.
    checks=[
       ("UPDATE analysis_artifacts SET comparison_version=listing_version WHERE artifact_id=repeat('e',64);",'jobwatch_migrator','check constraint'),
       ("INSERT INTO analysis_artifact_population VALUES (repeat('d',64),'99999999-9999-4999-8999-999999999999');",'jobwatch_collector','foreign key constraint'),
       ("DELETE FROM analysis_artifact_population;",'jobwatch_collector','permission denied'),
       ("UPDATE analysis_artifacts SET comparison_version=NULL;",'jobwatch_collector','permission denied'),
       ("SELECT * FROM jobwatch.analysis_artifact_population;",'jobwatch_chat_readonly','permission denied')]
    for statement,role,error in checks:
        sql(statement,role,expected=error)
    sql('BEGIN;\n'+m5.read_text()+'\nCOMMIT;')
    migrations.append(m5.name)
    sql("""SELECT * FROM research_version_history;
           SELECT * FROM research_listing_claims;
           SELECT * FROM research_claim_support;
           SELECT * FROM research_listing_observations;
           SELECT * FROM research_claim_supersessions;
           SELECT * FROM research_analysis_envelopes;
           SELECT * FROM research_analysis_failures;""",role='jobwatch_owner')
    sql('GRANT USAGE ON SCHEMA jobwatch TO jobwatch_chat_readonly,jobwatch_agent_readonly;')
    sql("SELECT * FROM research_listing_claims;",role='jobwatch_chat_readonly',expected='permission denied')
    sql((ROOT/'sql/postgresql/analysis_research_access.sql').read_text())
    for role in ('jobwatch_chat_readonly','jobwatch_agent_readonly'):
        sql("SELECT * FROM research_listing_claims;",role=role)
        sql("SELECT * FROM analysis_artifacts;",role=role,expected='permission denied')
        sql("SELECT * FROM payloads;",role=role,expected='permission denied')
        sql("DELETE FROM research_listing_claims;",role=role,expected='cannot delete from view')
    print(f'PASS: {len(migrations)} migrations; M1–M4 populated upgrade, M5 projections and 19 rejection checks.')
    if args.partial_pg16:
        print('PARTIAL PostgreSQL 16 only: migrations 0004 and 0014 omitted; PG17 Docker qualification still required.')
