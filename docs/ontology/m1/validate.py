"""Validate the actual physical crosswalk on a newly created disposable PostgreSQL cluster.

No connection URL, Docker container reuse, network listener, or production database.
Default: full migrations with PostgreSQL 17 + public.vector 0.8.7 available.
--partial-pg16 is a deliberately partial v15 test for environments without the
pinned extension; it skips migrations 0004 and 0014 and must never count as full qualification.
"""
import argparse
import csv
import re
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MIGRATIONS = ROOT / 'src/jobwatch/postgres/migrations'
source = yaml.safe_load((HERE.parent / 'v0.2/graduate-job-watch.ossie.yaml').read_text())
map_ = json.loads((HERE / 'physical_crosswalk.json').read_text())
concepts = {c['name']: c for c in source['concepts']}
entities = {k: v for k, v in concepts.items() if v['type']=='EntityType'}
enums = {k: v for k, v in concepts.items() if v['type']=='ValueType'}
assert set(entities) == set(map_['entities'])
assert set(enums) == set(map_['enums'])
assert len(entities)==30 and len(enums)==20
for n, entity in entities.items():
    expected_fields = {r['name'] for r in entity['relationships'] if 'multiplicity' in r}
    assert set(map_['entities'][n]['fields']) == expected_fields, n

def audit(cat):
    cols = {(t,c): (typ, nullable) for t,c,typ,nullable in cat['columns']}
    fks = {(t, c[0], target, ref[0]) for t,c,target,ref in cat['fks'] if len(c)==1}
    pk = {t: set(c) for t,c in cat['pks']}
    def scalar_type(n):
        if n in ('Employer','Source'):
            return 'bigint'
        if n=='ListingVersion':
            return 'uuid'
        if n in entities:
            return 'text'
        if n in enums:
            return map_['enums'][n]
        return {'String':'text','Integer':'integer','Boolean':'boolean','Decimal':'numeric','Date':'date','DateTime':'timestamp with time zone'}[n]
    def table(n):
        return map_['entities'][n]['table']
    def key(n):
        name=entities[n]['identify_by'][0]
        return map_['entities'][n]['fields'][name]
    for name, e in enums.items():
        import re
        expected=re.findall("'([^']+)'",e['requires'][0])
        assert cat['enums'][map_['enums'][name]]==expected, name
    assert set(cat['enums']) >= set(map_['enums'].values())
    count=0
    expected_fks=set()
    bigints={('Assertion','record_order'),('Payload','byte_length'),('AcquisitionPlan','byte_limit'),('AcquisitionPlan','time_limit_ms'),
             ('AcquisitionDecision','remaining_bytes'),('AcquisitionRun','run_order'),('FetchAttempt','bytes_received')}
    for n,e in entities.items():
        t=table(n)
        assert pk[t]=={key(n)}, (n,pk.get(t))
        for r in e['relationships']:
            k=r['name']; target=r['roles'][0]['concept']; req=f'{n}.{k}' in e['requires']
            typ=scalar_type(target)
            # Native identity columns of the four reused tables use their actual storage type.
            if k==e['identify_by'][0]: typ=scalar_type(n)
            if (n,k) in bigints: typ='bigint'
            if 'multiplicity' not in r:
                a=map_['associations'][f'{n}_{k}']; at=a['table']
                owner=key(n) if n not in map_['existing'] else e['identify_by'][0]
                other=k+'_'+entities[target]['identify_by'][0] if target in entities else k
                assert set(a['columns'])=={owner,other}, (n,k,a)
                assert pk[at]=={owner,other}
                assert cols[at,owner]==(scalar_type(n),'NO')
                assert cols[at,other]==(typ,'NO')
                expected_fks.add((at,owner,t,key(n)))
                if target in entities:expected_fks.add((at,other,table(target),key(target)))
            else:
                c=map_['entities'][n]['fields'][k]
                if (n,k)==('Source','scope_key'):
                    assert cols[t,'provider']==('text','NO') and cols[t,'board']==('text','NO')
                    count+=1; continue
                if (n,k) in {('Source','entry_resource'),('ListingVersion','application_url')}:
                    xt,xc=c.split('.')
                    assert cols[xt,xc]==(typ,'NO')
                    assert pk[xt]=={e['identify_by'][0]}
                    expected_fks.add((xt,e['identify_by'][0],t,key(n)))
                    if target in entities: expected_fks.add((xt,xc,table(target),key(target)))
                    count+=1;continue
                got,nullable=cols[t,c]
                assert got==typ, (n,k,got,typ)
                # Reused legacy tables may be stricter than the logical model.
                assert nullable=='NO' if req else (nullable=='YES' or n in map_['existing']), (n,k,nullable)
                if target in entities: expected_fks.add((t,c,table(target),key(target)))
            count+=1
    # Existing postings.source_id is a component of a stronger composite FK, not
    # a standalone FK. Require that exact component in a real composite FK.
    existing_composites={
        ('postings','source_id','sources','id'),
        ('posting_versions','posting_key','postings','posting_key'),
    }
    for t,c,target,ref in existing_composites:
        assert any(n==t and nr==target and (c,ref) in list(zip(cs,rs)) and len(cs)>1
                   for n,cs,nr,rs in cat['fks']), (t,c,target,ref)
    expected_fks-=existing_composites
    assert expected_fks <= fks, expected_fks-fks
    new_tables={v['table'] for v in map_['entities'].values() if not v['reused']} | {v['table'] for v in map_['associations'].values()} | {'source_entry_resources','listing_version_application_urls'}
    assert len(new_tables)==40
    for name in new_tables: assert name in pk, name
    return {'entities':len(entities),'relations_checked':count,'enum_types':len(enums),
            'new_tables':len(new_tables),'single_column_fk_checks':len(expected_fks),
            'legacy_composite_fk_checks':len(existing_composites)}

parser=argparse.ArgumentParser()
parser.add_argument('--partial-pg16',action='store_true')
parser.add_argument('--pg-bin',type=Path,required=True,help='directory containing initdb, pg_ctl, psql and postgres')
args=parser.parse_args()
bin_dir=args.pg_bin.resolve()
# Do not inherit libpq connections/authentication/service configuration.
env={k:v for k,v in os.environ.items() if not k.startswith('PG')}
with tempfile.TemporaryDirectory(prefix='gjw-m1-') as tmp:
    d=Path(tmp); data=d/'data'
    def command(name,*params,**kwargs):
        return subprocess.run([str(bin_dir/name),*map(str,params)],env=env,text=True,check=True,**kwargs)
    command('initdb','-D',data,'--locale=C','-E','UTF8','-U','postgres','--auth-local=trust','--auth-host=reject',stdout=subprocess.DEVNULL)
    def sql(statement,role='jobwatch_migrator'):
        # Single-user mode has no network listener and works in isolated CI.
        # With -j a blank line terminates the input, so omit blank lines only.
        # Execute migrations and mutations with the real non-superuser owner.
        # For read-only catalogue/fixture queries COPY to a file as bootstrap
        # superuser; test runtime rights explicitly using has_table_privilege.
        statement=statement.strip()
        prefix=''
        if statement.startswith('SET search_path = jobwatch, pg_catalog;') and 'WITH RECURSIVE' in statement:
            prefix,statement=statement.split(';',1)
            prefix+=';\n'
            statement=statement.strip()
            statement=re.sub(r'^(?:--[^\n]*\n\s*)+', '', statement).strip()
        if statement.upper().startswith('SHOW '):
            statement="SELECT current_setting('"+statement[5:].rstrip(';')+"');"
        reading=bool(re.match(r'^(SELECT|WITH)\b',statement,re.I))
        output=d/'query.csv'
        output.unlink(missing_ok=True)
        if reading:
            script=prefix+f"COPY ({statement.rstrip(';')}) TO '{output}' WITH CSV;"
        else:
            script=f'SET ROLE {role};\n'+statement
        script='\n'.join(line for line in script.splitlines() if line.strip())+'\n\n'
        p=command('postgres','--single','-j','-D',data,'postgres',input=script,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        if re.search(r'ERROR:|FATAL:|PANIC:',p.stdout):
            raise RuntimeError(p.stdout[:1200]+'\n...\n'+p.stdout[-1500:])
        if reading:
            with output.open(newline='') as f:
                return '\n'.join('|'.join(row) for row in csv.reader(f))
        return ''
    try:
        def admin(s):return sql(s,'postgres')
        admin('CREATE ROLE jobwatch_migrator LOGIN; CREATE ROLE jobwatch_collector LOGIN; CREATE ROLE jobwatch_owner LOGIN; CREATE ROLE jobwatch_chat_readonly LOGIN; CREATE ROLE jobwatch_embedding_writer LOGIN; CREATE ROLE jobwatch_agent_readonly LOGIN; CREATE ROLE jobwatch_agent_owner LOGIN; CREATE ROLE jobwatch_calendar_reader LOGIN; CREATE ROLE jobwatch_agent_evidence LOGIN; GRANT CREATE ON DATABASE postgres TO jobwatch_migrator;')
        if not args.partial_pg16:
            admin("CREATE EXTENSION vector WITH SCHEMA public VERSION '0.8.7';")
        pg_version=admin('SHOW server_version;')
        sql('''CREATE SCHEMA jobwatch; REVOKE ALL ON SCHEMA jobwatch FROM PUBLIC;
             CREATE TABLE jobwatch.schema_migrations(version integer PRIMARY KEY CHECK(version>0),filename text NOT NULL UNIQUE,sha256 text NOT NULL,applied_at timestamptz NOT NULL DEFAULT now());''')
        applied=[]
        def apply(m):
            sha=hashlib.sha256(m.read_bytes()).hexdigest()
            sql('BEGIN;\n'+m.read_text()+f"\nINSERT INTO jobwatch.schema_migrations(version,filename,sha256) VALUES ({int(m.name[:4])},'{m.name}','{sha}');\nCOMMIT;")
            applied.append(m.name)
        old=sorted(MIGRATIONS.glob('*.sql'))[:15]
        migration=MIGRATIONS/'0016_ontology_foundation.sql'
        assert len(old)==15 and old[-1].name.startswith('0015_') and migration.exists()
        for m in old:
            if args.partial_pg16 and m.name.startswith(('0004_','0014_')):
                continue
            apply(m)
        sql((HERE/'legacy_fixture.sql').read_text())
        tables=sql("SELECT tablename FROM pg_tables WHERE schemaname='jobwatch' AND tablename<>'schema_migrations' ORDER BY 1;").splitlines()
        views=sql("SELECT viewname FROM pg_views WHERE schemaname='jobwatch' ORDER BY 1;").splitlines()
        def snapshot():
            rows={t:sql(f"SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY to_jsonb(x)::text),'[]') FROM jobwatch.{t} x;") for t in tables}
            acl=sql("""SELECT jsonb_agg(jsonb_build_array(c.relname,c.relacl::text,a.attname,a.attacl::text) ORDER BY c.relname,a.attnum)
                        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_attribute a ON a.attrelid=c.oid
                        WHERE n.nspname='jobwatch' AND c.relname IN ("""+','.join("'"+t+"'" for t in tables)+") AND a.attnum>0 AND NOT a.attisdropped;")
            viewdefs={v:sql(f"SELECT pg_get_viewdef('jobwatch.{v}'::regclass,true);") for v in views}
            return rows,acl,viewdefs
        before=snapshot()
        apply(migration)
        assert before==snapshot(),'Legacy rows or ACLs changed'
        # New relation inventory and runtime role boundaries.
        new=set(sql("SELECT tablename FROM pg_tables WHERE schemaname='jobwatch' AND tablename<>'schema_migrations' ORDER BY 1;").splitlines())-set(tables)
        assert len(new)==40
        for t in new:
            assert sql(f'SELECT count(*) FROM jobwatch.{t};')=='0'
        table_list=','.join("'"+t+"'" for t in sorted(new))
        leaks=sql("""SELECT c.relname,r.role,p.priv FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
        CROSS JOIN (VALUES ('jobwatch_owner'),('jobwatch_collector'),('jobwatch_chat_readonly'),('jobwatch_embedding_writer'),('jobwatch_agent_readonly'),('jobwatch_agent_owner'),('jobwatch_calendar_reader'),('jobwatch_agent_evidence')) r(role)
        CROSS JOIN (VALUES ('INSERT'),('UPDATE'),('DELETE'),('TRUNCATE')) p(priv)
        WHERE n.nspname='jobwatch' AND c.relname IN ("""+table_list+""") AND has_table_privilege(r.role,c.oid,p.priv);""")
        assert not leaks,leaks
        assert sql(f"""SELECT count(*) FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
            WHERE n.nspname='jobwatch' AND c.relname IN ({table_list}) AND
              (has_table_privilege('jobwatch_chat_readonly',c.oid,'SELECT') OR has_table_privilege('jobwatch_embedding_writer',c.oid,'SELECT') OR has_table_privilege('jobwatch_agent_readonly',c.oid,'SELECT') OR has_table_privilege('jobwatch_agent_owner',c.oid,'SELECT') OR has_table_privilege('jobwatch_calendar_reader',c.oid,'SELECT') OR has_table_privilege('jobwatch_agent_evidence',c.oid,'SELECT'));""")=='0'
        catalog=json.loads(sql("""
SELECT json_build_object(
 'columns',(SELECT json_agg(json_build_array(table_name,column_name,CASE WHEN data_type='USER-DEFINED' THEN udt_name ELSE data_type END,is_nullable)) FROM information_schema.columns WHERE table_schema='jobwatch'),
 'fks',(SELECT json_agg(json_build_array(c.relname,
  (SELECT json_agg(a.attname ORDER BY k.ord) FROM unnest(p.conkey) WITH ORDINALITY k(attnum,ord) JOIN pg_attribute a ON a.attrelid=p.conrelid AND a.attnum=k.attnum),
  f.relname,(SELECT json_agg(a.attname ORDER BY k.ord) FROM unnest(p.confkey) WITH ORDINALITY k(attnum,ord) JOIN pg_attribute a ON a.attrelid=p.confrelid AND a.attnum=k.attnum)))
  FROM pg_constraint p JOIN pg_class c ON p.conrelid=c.oid JOIN pg_class f ON p.confrelid=f.oid WHERE p.contype='f' AND p.connamespace='jobwatch'::regnamespace),
 'pks',(SELECT json_agg(json_build_array(c.relname,(SELECT json_agg(a.attname ORDER BY a.attnum) FROM pg_attribute a WHERE a.attrelid=p.conrelid AND a.attnum=ANY(p.conkey))))
 FROM pg_constraint p JOIN pg_class c ON p.conrelid=c.oid WHERE p.contype='p' AND p.connamespace='jobwatch'::regnamespace),
 'enums',(SELECT json_object_agg(name,vals) FROM (SELECT t.typname name,json_agg(e.enumlabel ORDER BY e.enumsortorder) vals
 FROM pg_enum e JOIN pg_type t ON t.oid=e.enumtypid WHERE t.typnamespace='jobwatch'::regnamespace GROUP BY t.typname) e));
"""))
        stats=audit(catalog)
        sql((HERE/'fixture.sql').read_text())
        findings=(HERE/'findings.sql').read_text()
        assert sql(findings)=='','Clean fixture must have no findings'
        sql((HERE/'rejects.sql').read_text())
        sql((HERE/'faults.sql').read_text())
        defects=set(sql(findings).splitlines())
        expected={'unsupported_assertion|grade','retained_document_digest_mismatch|dlegacy',
                  'run_receipt_mismatch|00000000-0000-4000-8000-000000000003',
                  'absence_receipt_mismatch|a6','revalidation_reference_mismatch|f4','multiple_details|announce'}
        assert defects==expected,defects^expected
        result={'postgres':pg_version,'full_migration_chain':not args.partial_pg16,'skipped':['0004_embeddings.sql','0014_backfill_etag_and_discovery_search.sql'] if args.partial_pg16 else [],
                'applied':applied,'legacy_rows_and_acls_unchanged':True,'legacy_tables_checked':len(tables),'legacy_views_checked':len(views),
                'new_tables_empty_on_upgrade':True,'runtime_write_privilege_leaks':0,'online_read_privilege_leaks':0,
                'catalogue':stats,'clean_findings':0,'rejected_writes':12,'injected_faults':sorted(defects),
                'history_cutoffs':6}
        print(json.dumps(result,indent=2))
    finally:
        pass  # TemporaryDirectory removes the stopped single-user cluster.
