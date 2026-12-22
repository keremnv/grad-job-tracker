"""Disposable, non-network M2 migration/privilege rehearsal. No database URL."""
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
with tempfile.TemporaryDirectory(prefix='gjw-m2-') as tmp:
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
        if m.name.startswith('0017_'):
            # Populate an M1 fixture *before* the M2 guard is installed.
            sql((HERE.parent/'m1/legacy_fixture.sql').read_text())
            sql((HERE.parent/'m1/fixture.sql').read_text())
        sql('BEGIN;\n'+m.read_text()+'\nCOMMIT;')
        migrations.append(m.name)
    # Actual runtime role: can insert new receipt and exact bytes, transition
    # once, and cannot rewrite payloads or terminal receipts.
    sql("""BEGIN;
          SELECT set_config('jobwatch.actor','test:m2-sql',true);
          INSERT INTO acquisition_runs(acquisition_run_id,plan,scope_key,scope_definition,status,publication_status,registered_at)
           VALUES ('m2-probe','explore','example-site','public site','running','pending',clock_timestamp());
          INSERT INTO fetch_attempts(fetch_attempt_id,run,resource,purpose,method,requested_uri,variant_key,outcome,reserved_at)
           VALUES ('m2-probe-fetch','m2-probe','home','seed','GET','https://example.invalid/careers','public-html','reserved',clock_timestamp());
          INSERT INTO payloads(sha256,byte_length,stored_bytes)
           SELECT encode(sha256(b),'hex'),octet_length(b),b FROM (VALUES (convert_to('m2 original','UTF8'))) p(b);
          INSERT INTO captured_representations(captured_representation_id,run,resource,origin_attempt,payload,kind,completeness,captured_at,recorded_at)
           SELECT 'm2-probe-capture','m2-probe','home','m2-probe-fetch',sha256,'http_body','complete',now(),now()
             FROM payloads WHERE stored_bytes=convert_to('m2 original','UTF8');
          UPDATE fetch_attempts SET outcome='response',status_code=200,bytes_received=11,dispatched_at=reserved_at,
             finished_at=clock_timestamp(),result_recorded_at=clock_timestamp()
             WHERE fetch_attempt_id='m2-probe-fetch';
          UPDATE acquisition_runs SET status='completed',publication_status='not_published',
             finished_at=clock_timestamp(),result_recorded_at=clock_timestamp(),termination_reason='probe'
             WHERE acquisition_run_id='m2-probe';
          COMMIT;""",role='jobwatch_collector')
    for statement,role,error in [
        ("UPDATE payloads SET stored_bytes=stored_bytes WHERE stored_bytes=convert_to('m2 original','UTF8');",'jobwatch_collector','permission denied'),
        ("DELETE FROM captured_representations WHERE captured_representation_id='m2-probe-capture';",'jobwatch_collector','permission denied'),
        ("UPDATE fetch_attempts SET outcome='response' WHERE fetch_attempt_id='m2-probe-fetch';",'jobwatch_collector','reserved-to-terminal'),
        ("UPDATE acquisition_runs SET status='completed' WHERE acquisition_run_id='m2-probe';",'jobwatch_collector','pending-to-terminal'),
        ("SELECT * FROM jobwatch.payloads;",'jobwatch_chat_readonly','permission denied'),
        ("INSERT INTO payloads VALUES ('wrong',1,convert_to('x','UTF8'));",'jobwatch_collector','check constraint'),
    ]:
        sql(statement,role,expected=error)
    print(f'PASS: {len(migrations)} migrations, populated M1 upgrade, capture role transitions and six rejection checks.')
    if args.partial_pg16:
        print('PARTIAL PostgreSQL 16 only: migrations 0004 and 0014 omitted; PG17 Docker qualification still required.')
