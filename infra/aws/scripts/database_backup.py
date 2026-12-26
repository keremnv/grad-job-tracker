#!/usr/bin/env python3
"""Real PostgreSQL custom archives, snapshot-consistent receipts and verified fresh restores.

CLI defaults to local peer authentication. No credentials in commands or manifests.
S3 upload is explicit; the instance can write backups but cannot read/delete them.
"""
import argparse
import base64
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from uuid import uuid4

from jobwatch.postgres.connection import connect
from jobwatch.postgres.import_plan import digest
from jobwatch.postgres.importer import primitive, schema_snapshot
from jobwatch.postgres.git_snapshot import ImportProblem
from jobwatch.postgres.schema_contract import approved_inventory, expected_tables


class BackupError(RuntimeError):
    pass


def utility(arguments, *, input=None):
    # libpq obtains local identity/service settings from environment, never a DSN argument.
    process = subprocess.run(arguments, input=input, capture_output=True, timeout=2400)
    if process.returncode:
        raise BackupError('PostgreSQL utility failed; private stderr omitted')
    return process.stdout


def security_snapshot(conn):
    return {
        'database': conn.execute("""SELECT pg_get_userbyid(datdba) AS owner,
            ARRAY(SELECT a::text FROM unnest(COALESCE(datacl,acldefault('d',datdba))) a ORDER BY a::text COLLATE "C") AS acl
            FROM pg_database WHERE datname=current_database()""").fetchone(),
        'role_settings': conn.execute("""SELECT pg_get_userbyid(setrole) AS role,
            CASE WHEN setdatabase=0 THEN 'cluster' ELSE 'database' END AS scope,setconfig FROM pg_db_role_setting
            WHERE setdatabase=(SELECT oid FROM pg_database WHERE datname=current_database())
               OR (setdatabase=0 AND pg_get_userbyid(setrole) LIKE 'jobwatch_%') ORDER BY 1,2""").fetchall(),
        'roles': conn.execute("""SELECT rolname,rolsuper,rolinherit,rolcreaterole,rolcreatedb,rolcanlogin,rolreplication,rolbypassrls,rolconnlimit
            FROM pg_roles WHERE rolname IN ('jobwatch_owner','jobwatch_collector','jobwatch_migrator','jobwatch_embedding_writer','jobwatch_chat_readonly','jobwatch_agent_readonly','jobwatch_agent_owner','jobwatch_calendar_reader','jobwatch_agent_evidence','jobwatch_corroborator') ORDER BY rolname""").fetchall(),
        'memberships': conn.execute("""SELECT pg_get_userbyid(roleid) AS role,pg_get_userbyid(member) AS member,admin_option
            FROM pg_auth_members WHERE pg_get_userbyid(roleid) LIKE 'jobwatch_%' OR pg_get_userbyid(member) LIKE 'jobwatch_%'
            ORDER BY 1,2""").fetchall(),
    }


FINGERPRINT_MODE = 'postgres-jsonb-row-sha256-v2'
LEGACY_STREAMING = 'streaming-row-sha256-v1'
LEGACY_MODES = (None, LEGACY_STREAMING)


def manifest_mode(manifest):
    mode = manifest.get('fingerprint_mode')
    if mode not in (*LEGACY_MODES, FINGERPRINT_MODE):
        raise BackupError('Unknown backup fingerprint mode; use matching recovery software')
    return mode


def _fingerprint_tables(conn, *, mode, allow_prefix):
    try:
        version, inventory = approved_inventory(conn, allow_prefix=allow_prefix)
    except ImportProblem as exc:
        raise BackupError(str(exc)) from None
    if mode in LEGACY_MODES:
        # A legacy manifest never certifies populated ontology tables. Admit
        # old approved prefixes, but refuse a partial proof of newer data.
        legacy = set(expected_tables(min(version, 15)))
        if any(conn.execute('SELECT EXISTS(SELECT 1 FROM jobwatch.'+table+') AS present').fetchone()['present']
               for table in inventory if table not in legacy):
            raise BackupError('Legacy fingerprint cannot certify populated ontology tables')
        inventory = tuple(table for table in inventory if table in legacy)
    else:
        # Stable PostgreSQL 17 JSONB rendering, including BYTEA, NUMERIC,
        # timestamp, generated fields and vectors. Hash in the database so
        # binary captures and private text do not cross the wire or get
        # expanded into Python strings/floats. The dump still contains bytes.
        for setting, value in (('TimeZone','UTC'),('DateStyle','ISO, YMD'),
                               ('IntervalStyle','postgres'),('bytea_output','hex'),
                               ('extra_float_digits','3'),('search_path','jobwatch,pg_catalog')):
            conn.execute('SELECT pg_catalog.set_config(%s,%s,true)', (setting,value))
    tables = {}
    for table in inventory:
        if mode == FINGERPRINT_MODE:
            row_hashes = []
            # inventory is an explicit checked migration allowlist
            with conn.cursor(name=f'jobwatch_fp_{table}') as cur:
                cur.itersize = 200
                cur.execute('SELECT pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to('
                            "pg_catalog.to_jsonb(t)::text, 'UTF8')), 'hex') AS row_sha256 "
                            'FROM jobwatch.' + table + ' AS t')
                for row in cur:
                    row_hashes.append(row['row_sha256'])
            row_hashes.sort()
            tables[table] = {'count': len(row_hashes), 'sha256': digest(row_hashes)}
        elif mode == LEGACY_STREAMING:
            row_hashes = []
            with conn.cursor(name=f'jobwatch_fp_{table}') as cur:
                cur.itersize = 200
                cur.execute('SELECT * FROM jobwatch.' + table)
                for row in cur:
                    row_hashes.append(digest(primitive(row)))
            row_hashes.sort()
            tables[table] = {'count': len(row_hashes), 'sha256': digest(row_hashes)}
        else:
            rows = [primitive(r) for r in conn.execute('SELECT * FROM jobwatch.' + table)]
            tables[table] = {'count': len(rows), 'sha256': digest(sorted(rows, key=digest))}
    security = security_snapshot(conn)
    schema = schema_snapshot(conn)
    if mode == FINGERPRINT_MODE:
        # Enum ordering is part of the ontology contract. Also cover sequence
        # definition (not just archived state), and row-level policy definitions.
        schema['enums'] = conn.execute("""SELECT t.typname,e.enumlabel,
            e.enumsortorder::text AS ordinal,pg_get_userbyid(t.typowner) AS owner,
            t.typacl::text AS acl FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
            JOIN pg_enum e ON e.enumtypid=t.oid WHERE n.nspname='jobwatch'
            ORDER BY t.typname,e.enumsortorder""").fetchall()
        # pg_dump reconstructs enum labels in order; it may renumber fractional
        # enum sort positions after ALTER TYPE ADD VALUE BEFORE/AFTER.
        for row in schema['enums']:
            row.pop('ordinal')
        schema['sequence_definitions'] = conn.execute("""SELECT sequencename,data_type::text,
            start_value,min_value,max_value,increment_by,cycle,cache_size
            FROM pg_sequences WHERE schemaname='jobwatch' ORDER BY sequencename""").fetchall()
        schema['policies'] = conn.execute("""SELECT tablename,policyname,permissive,roles,cmd,qual,with_check
            FROM pg_policies WHERE schemaname='jobwatch' ORDER BY tablename,policyname""").fetchall()
    return {'tables': tables, 'schema_sha256': digest(schema), 'security_sha256': digest(security)}


def fingerprint(conn, *, mode=FINGERPRINT_MODE, allow_prefix=False):
    import psycopg
    if mode not in (*LEGACY_MODES, FINGERPRINT_MODE):
        raise BackupError('Unknown backup fingerprint mode')
    if conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE:
        with conn.transaction():
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            return _fingerprint_tables(conn, mode=mode, allow_prefix=allow_prefix)
    return _fingerprint_tables(conn, mode=mode, allow_prefix=allow_prefix)


def fingerprint_for_manifest(conn, manifest):
    # Do not silently migrate a restore or apply a changed algorithm to old
    # receipts. Approval of an exact earlier ledger prefix is sufficient here.
    return fingerprint(conn, mode=manifest_mode(manifest), allow_prefix=True)


def extension_requirements(conn):
    rows = conn.execute('''SELECT e.extname,e.extversion,n.nspname AS schema,
        pg_get_userbyid(e.extowner) AS owner FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace
        WHERE e.extname='vector' ORDER BY e.extname''').fetchall()
    if len(rows) != 1 or rows[0]['extversion'] != '0.8.7' or rows[0]['schema'] != 'public':
        raise BackupError('Expected separately provisioned public.vector 0.8.7')
    return rows


def prepare_recovery_roles(conn, manifest):
    """Explicit admin prerequisite on a fresh target, never called by restore().

    Passwords are never archived/created. Refuse elevated/unknown roles, memberships,
    settings outside the bounded application defaults, or existing role drift.
    Older format-2 manifests retain their documented manual prerequisites.
    """
    from psycopg import sql
    req = manifest.get('security_requirements')
    if not req:
        raise BackupError('Older archive: use its pinned documented role prerequisites')
    fresh_restore_target(conn, manifest['extensions'])
    names = {'jobwatch_owner','jobwatch_collector','jobwatch_migrator',
             'jobwatch_embedding_writer','jobwatch_chat_readonly','jobwatch_agent_readonly',
             'jobwatch_agent_owner','jobwatch_calendar_reader','jobwatch_agent_evidence','jobwatch_corroborator'}
    allowed_settings = {'search_path','default_transaction_read_only','statement_timeout',
        'lock_timeout','idle_in_transaction_session_timeout','transaction_timeout','work_mem'}
    if req['memberships']:
        raise BackupError('Unexpected recovery role memberships')
    with conn.transaction():
        for role in req['roles']:
            name=role['rolname']
            if name not in names or any(role[k] for k in ('rolsuper','rolcreaterole','rolcreatedb','rolreplication','rolbypassrls')):
                raise BackupError('Unexpected recovery role authority')
            old=conn.execute("SELECT rolname,rolsuper,rolinherit,rolcreaterole,rolcreatedb,rolcanlogin,rolreplication,rolbypassrls,rolconnlimit FROM pg_roles WHERE rolname=%s",(name,)).fetchone()
            if old is not None and dict(old)!=role:
                raise BackupError('Existing recovery role differs; never reset it')
            if old is None:
                conn.execute(sql.SQL('CREATE ROLE {} {} {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT {}').format(
                    sql.Identifier(name),sql.SQL('LOGIN' if role['rolcanlogin'] else 'NOLOGIN'),
                    sql.SQL('INHERIT' if role['rolinherit'] else 'NOINHERIT'),sql.Literal(role['rolconnlimit'])))
            acl=next((a.split('=',1)[1].split('/',1)[0] for a in req['database']['acl'] if a.startswith(name+'=')),None)
            if acl is not None:
                if acl=='c':privileges='CONNECT'
                elif name=='jobwatch_migrator' and set(acl)=={'C','c'}:privileges='CONNECT,CREATE'
                else:raise BackupError('Unexpected runtime database grant')
                conn.execute(sql.SQL('GRANT '+privileges+' ON DATABASE {} TO {}').format(sql.Identifier(conn.info.dbname),sql.Identifier(name)))
        for row in req['role_settings']:
            if row['role'] not in names or row['scope'] not in ('cluster','database'):
                raise BackupError('Unexpected recovery settings target')
            for item in row['setconfig']:
                key,sep,value=item.partition('=')
                if not sep or key not in allowed_settings or len(value)>100:
                    raise BackupError('Unexpected recovery setting')
                if key=='search_path' and value.replace(' ','')!='jobwatch,pg_catalog':
                    raise BackupError('Unexpected recovery search path')
                scope=sql.SQL('') if row['scope']=='cluster' else sql.SQL(' IN DATABASE {}').format(sql.Identifier(conn.info.dbname))
                setting=sql.SQL('jobwatch,pg_catalog') if key=='search_path' else sql.Literal(value)
                conn.execute(sql.SQL('ALTER ROLE {}{} SET {} TO {}').format(sql.Identifier(row['role']),scope,sql.Identifier(key),setting))


def fresh_restore_target(conn, requirements):
    if extension_requirements(conn) != requirements:
        raise BackupError('Restore extension prerequisites differ from manifest')
    if conn.execute("SELECT count(*) AS n FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname NOT IN ('public','information_schema')").fetchone()['n']:
        raise BackupError('Restore target must be fresh, without an application schema')
    # Allow ONLY directly extension-owned public objects, not arbitrary functions/tables.
    for catalog, namespace in (('pg_class','relnamespace'), ('pg_proc','pronamespace'), ('pg_type','typnamespace'),
            ('pg_operator','oprnamespace'), ('pg_opclass','opcnamespace'), ('pg_opfamily','opfnamespace'),
            ('pg_collation','collnamespace'), ('pg_conversion','connamespace'), ('pg_ts_config','cfgnamespace'),
            ('pg_ts_dict','dictnamespace'), ('pg_ts_parser','prsnamespace'), ('pg_ts_template','tmplnamespace')):
        count = conn.execute(f'''SELECT count(*) AS n FROM pg_catalog.{catalog} o
            JOIN pg_namespace n ON n.oid=o.{namespace} WHERE n.nspname='public'
            AND NOT EXISTS (SELECT 1 FROM pg_depend d JOIN pg_extension e ON e.oid=d.refobjid
              WHERE d.classid='pg_catalog.{catalog}'::regclass AND d.objid=o.oid AND d.deptype='e'
                AND d.refclassid='pg_extension'::regclass AND e.extname='vector')
            AND NOT EXISTS (SELECT 1 FROM pg_type t JOIN pg_depend d ON d.objid=t.oid
              JOIN pg_extension e ON e.oid=d.refobjid WHERE '{catalog}'='pg_type' AND t.typarray=o.oid
                AND d.classid='pg_type'::regclass AND d.refclassid='pg_extension'::regclass
                AND d.deptype='e' AND e.extname='vector')''').fetchone()['n']
        if count:
            raise BackupError('Restore target contains unexpected public objects')


def archived_sequences(data, execute):
    # pg_restore emits escaped COPY data, not executed SQL. Only fixed pg_dump setval lines
    # are parsed; no source/owner text enters the receipt or a log.
    pattern = r"^SELECT pg_catalog\.setval\('jobwatch\.([a-z0-9_]+)', ([0-9]+), (true|false)\);$"
    if execute is utility:
        # Stream pg_restore from a private temporary file so multi-hundred-MB uncompressed SQL
        # is never buffered in Python RAM on a 2 GiB host.
        pairs = []
        with tempfile.NamedTemporaryFile(prefix='jobwatch-seq-', suffix='.dump') as tmp:
            os.fchmod(tmp.fileno(), 0o600)
            tmp.write(data)
            tmp.flush()
            proc = subprocess.Popen(
                ['pg_restore', '--file=-', '--data-only', '--schema=jobwatch', tmp.name],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
            try:
                assert proc.stdout is not None
                for raw_line in proc.stdout:
                    if raw_line.startswith(b"SELECT pg_catalog.setval('jobwatch."):
                        m = re.match(pattern, raw_line.decode('utf-8', errors='strict').rstrip('\r\n'))
                        if m:
                            pairs.append((m.group(1), m.group(2), m.group(3)))
                rc = proc.wait(timeout=2400)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
            if rc:
                raise BackupError('PostgreSQL utility failed; private stderr omitted')
    else:
        sql = execute(['pg_restore', '--file=-', '--data-only', '--schema=jobwatch'], input=data).decode('utf-8')
        pairs = re.findall(pattern, sql, re.MULTILINE)
    if len({p[0] for p in pairs}) != len(pairs):
        raise BackupError('Ambiguous archived sequence state')
    return {name: {'last_value': int(value), 'is_called': called == 'true'} for name, value, called in pairs}


def backup(conn, archive, *, execute=utility):
    if archive.exists() or archive.with_suffix('.json').exists():
        raise BackupError('Backup output already exists')
    if conn.info.server_version // 10000 != 17:
        raise BackupError('PostgreSQL 17 required')
    # A conservative recovery-point lower bound, before acquiring the snapshot.
    # Manifest creation/upload time must never stand in for snapshot freshness.
    backup_started_at = datetime.now(timezone.utc).isoformat()
    # pg_dump's external transaction uses precisely this snapshot. No lock during S3 upload.
    with conn.transaction():
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        conn.execute("SET LOCAL statement_timeout='30min'")
        conn.execute("SET LOCAL idle_in_transaction_session_timeout='30min'")
        before = fingerprint(conn)
        security = security_snapshot(conn)
        extensions = extension_requirements(conn)
        expected = {r['sequencename'] for r in conn.execute("SELECT sequencename FROM pg_sequences WHERE schemaname='jobwatch'")}
        exported = conn.execute('SELECT pg_export_snapshot() AS id').fetchone()['id']
        data = execute(['pg_dump', '--format=custom', '--schema=jobwatch', '--snapshot='+exported])
    if not data.startswith(b'PGDMP'):
        raise BackupError('Not a PostgreSQL custom archive')
    sequence_state = archived_sequences(data, execute)
    if set(sequence_state) != expected:
        raise BackupError('Archive sequence inventory mismatch')
    manifest = {'schema': 'jobwatch.aws-backup/2', 'fingerprint_mode': FINGERPRINT_MODE,
                'backup_started_at': backup_started_at,
                'created_at': datetime.now(timezone.utc).isoformat(),
                'archive_sha256': sha256(data).hexdigest(), 'archive_bytes': len(data),
                'postgres_version': conn.info.server_version, 'fingerprint': before,
                'sequences': sequence_state, 'extensions': extensions,
                'dump_version': execute(['pg_dump', '--version']).decode().strip(),
                'security_requirements': security}
    archive.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(archive, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(data)
    manifest_path = archive.with_suffix('.json')
    fd = os.open(manifest_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(manifest, stream, sort_keys=True, indent=2)
        stream.write('\n')
    return manifest


def restore(conn, archive, manifest, *, execute=utility):
    data = archive.read_bytes()
    if manifest.get('schema') != 'jobwatch.aws-backup/2':
        raise BackupError('Use the pinned pre-vector recovery bundle for backup format 1')
    manifest_mode(manifest)
    if sha256(data).hexdigest() != manifest['archive_sha256']:
        raise BackupError('Archive checksum/manifest mismatch')
    # Even an empty migrated schema is refused. No --clean, drop, truncate or trigger bypass.
    fresh_restore_target(conn, manifest['extensions'])
    if conn.info.server_version // 10000 != 17:
        raise BackupError('PostgreSQL 17 required')
    execute(['pg_restore', '--exit-on-error', '--single-transaction', '--dbname='+conn.info.dbname], input=data)
    with conn.transaction():
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        actual = fingerprint_for_manifest(conn, manifest)
        sequences = {r['sequencename']: dict(conn.execute('SELECT last_value,is_called FROM jobwatch.'+r['sequencename']).fetchone())
                     for r in conn.execute("SELECT sequencename FROM pg_sequences WHERE schemaname='jobwatch'")}
        if actual != manifest['fingerprint'] or sequences != manifest['sequences']:
            changed = [k for k in actual if actual[k] != manifest['fingerprint'].get(k)]
            raise BackupError('Restored database differs ('+','.join(changed)+
                              '); preserve this non-authoritative target for investigation')
        for view in ('research_postings', 'opportunity_workflow', 'source_health'):
            conn.execute('SELECT count(*) FROM jobwatch.'+view).fetchone()
    return {'schema': 'jobwatch.aws-restore/1', 'archive_sha256': manifest['archive_sha256'],
            'exact_rows_schema_and_sequences': True, 'ready_for_cutover': False}


def upload(archive, config, *, run_command=subprocess.run):
    """SSE-S3 + validated S3 SHA-256 receipts. No GetObject/HeadObject permission needed."""
    prefix = 'backups/'+datetime.now(timezone.utc).strftime('%Y/%m/%d/')+uuid4().hex
    receipts = []
    for path in (archive, archive.with_suffix('.json')):  # Manifest last marks a complete backup.
        data = path.read_bytes()
        if len(data) > 4_000_000_000:
            raise BackupError('Archive exceeds tested single-PutObject limit')
        checksum = base64.b64encode(sha256(data).digest()).decode('ascii')
        key = prefix+('.dump' if path == archive else '.json')
        result = run_command(['aws', 's3api', 'put-object', '--region', config['region'],
                              '--bucket', config['bucket'], '--key', key, '--body', str(path),
                              '--server-side-encryption', 'AES256', '--checksum-algorithm', 'SHA256',
                              '--checksum-sha256', checksum, '--output', 'json'],
                             capture_output=True, text=True, timeout=1200)
        if result.returncode:
            raise BackupError('S3 backup upload failed; private stderr omitted')
        receipt = json.loads(result.stdout)
        if receipt.get('ChecksumSHA256') != checksum or not receipt.get('VersionId'):
            raise BackupError('S3 did not confirm checksum and object version')
        receipts.append({'key': key, 'version_id': receipt['VersionId'], 'sha256': sha256(data).hexdigest()})
        if path == archive:
            # The completion manifest identifies the exact verified archive version for recovery.
            manifest_path = archive.with_suffix('.json')
            manifest = json.loads(manifest_path.read_text())
            manifest['archive_object'] = receipts[-1]
            manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2)+'\n')
    return receipts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('backup')
    b.add_argument('--output', type=Path)
    b.add_argument('--upload', action='store_true')
    b.add_argument('--receipt', type=Path, help='Private last-success receipt; requires --upload')
    r = sub.add_parser('restore')
    r.add_argument('archive', type=Path)
    r.add_argument('--manifest', type=Path, required=True)
    r.add_argument('--confirm-fresh-target', action='store_true', required=True)
    args = parser.parse_args()
    # Unix-peer production utility settings. No inherited password/host/service surprises.
    for key in tuple(os.environ):
        if key.startswith('PG'):
            os.environ.pop(key)
    os.environ.update(PGHOST='/run/jobwatch-postgresql', PGDATABASE='jobwatch', PGUSER='jobwatch_migrator')
    try:
        if args.command == 'backup' and args.receipt and not args.upload:
            raise BackupError('A completion receipt requires a confirmed S3 upload')
        with connect(purpose='migration') as conn:
            if conn.info.host != '/run/jobwatch-postgresql' or conn.info.user != 'jobwatch_migrator':
                raise BackupError('CLI requires local peer migration identity')
            os.environ['PGDATABASE'] = conn.info.dbname
            if args.command == 'restore':
                print(json.dumps(restore(conn, args.archive, json.loads(args.manifest.read_text()))))
            else:
                if not args.output and not args.upload:
                    raise BackupError('Choose a private output path or --upload')
                with tempfile.TemporaryDirectory(prefix='jobwatch-backup-') as directory:
                    archive = args.output or Path(directory)/'database.dump'
                    manifest = backup(conn, archive)
                    result = {'archive_sha256': manifest['archive_sha256'], 'archive_bytes': manifest['archive_bytes']}
                    if args.upload:
                        config = json.loads(Path('/etc/jobwatch/aws.json').read_text())
                        receipts = upload(archive, config)
                        if args.receipt:
                            from backup_monitor import record
                            record(archive, receipts, args.receipt)
                        result['s3_checksum_and_version_confirmed'] = True
                    print(json.dumps(result))
        return 0
    except Exception:
        print('Backup/restore failed; private diagnostics omitted. Do not promote or overwrite a database.', file=__import__('sys').stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
