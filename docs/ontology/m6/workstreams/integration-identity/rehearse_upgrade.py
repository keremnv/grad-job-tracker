"""Staged upgrade, failure, recovery and mixed-release rehearsal on a populated synthetic version-15 database.

Use --from-23 with --archive and --manifest for the isolated 0024 upgrade and restore only.

  .venv/bin/python docs/ontology/m6/workstreams/integration-identity/rehearse_upgrade.py --work NEW_PRIVATE_DIR

An older release (default: main at the start of this work) creates, fills and backs up its own database. This checkout restores that
backup elsewhere, applies one stage at a time and compares everything version 15 contained. No network, no AWS, no real records:
each database is a new container without a network, reached through a socket in the work directory. Prints one JSON report.
Exit status 0 only if every check holds. Containers are removed at the end; the work directory is kept.

  ... --work NEW_PRIVATE_DIR --archive BACKUP.dump --manifest BACKUP.json

For the owner: the same restore, interruption, staged upgrade and recovery on a downloaded real backup, without the synthetic rows and
without running either release's daily work. The report has table names, row counts, sizes and timings, no stored text. The work directory
then holds private data: keep it out of Git and shared folders, and delete it when finished.
"""
import argparse
import contextlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'infra/aws/scripts'), str(ROOT / 'tests/postgres'), str(ROOT / 'tests')]
IMAGE = 'jobwatch-postgres-vector:17.11-0.8.7'
MAIN = 'efe7c016467d77ca17a0fcace24e5858956f473a'
# Pull request, commit and last migration of every stage that adds one.
STAGES = ((8, '95edbb006e36050ddab5a3e578359e1a23e37536', 17), (9, '639543ba2c65c51211b879f3ac7e13688f793d42', 18),
          (10, '8495bd0217869bca3a24cc2cdc577fe7e6b9074a', 19), (11, 'a47b95117b002f2176a2e88b0c74635d7d5e1998', 20),
          (12, '81eb7a6bae0903015a44a0a2c627527126d1b367', 22), (13, '9e4ccfa', 23))
ROLES = ('jobwatch_migrator', 'jobwatch_collector', 'jobwatch_owner', 'jobwatch_embedding_writer', 'jobwatch_chat_readonly', 'jobwatch_agent_readonly',
         'jobwatch_agent_owner', 'jobwatch_calendar_reader', 'jobwatch_agent_evidence', 'jobwatch_corroborator')
RELEASE_PYTHON = sys.executable   # --release-python: an environment with only what build_release.py ships
BEFORE = ('bootstrap', 'vector_extension', 'embedding_access', 'agent_roles')   # access scripts run before / after version 15
AFTER = ('agent_access', 'lead_deadline_access', 'posting_deadline_access', 'calendar_selection_access', 'discovery_access', 'directory_discovery_access',
         'discovery_fidelity_access', 'agent_evidence_roles', 'chat_readonly')


# Audited changes after the last audit entry in a backup: what a return to that backup loses and someone has to repeat. No private values.
CHANGES = "SELECT table_name,op,count(*) AS n FROM jobwatch.owner_audit WHERE id>%s GROUP BY 1,2 ORDER BY 1,2"


class Box:
    """One disposable database server. Removed by the token it was created with."""

    def __init__(self, work, name):
        self.token, self.name = uuid4().hex, f'jobwatch-upgrade-{name}-{uuid4().hex[:8]}'
        self.socket = work / f'socket-{name}'
        self.socket.mkdir()
        self.socket.chmod(0o777)   # the parent directory is private
        self.docker('run', '-d', '--pull', 'never', '--name', self.name, '--label', 'jobwatch.upgrade=' + self.token, '--network', 'none', '--shm-size', '256m',
                    '-e', 'POSTGRES_HOST_AUTH_METHOD=trust', '-e', 'POSTGRES_INITDB_ARGS=--encoding=UTF8 --locale=C.UTF-8',
                    '-v', f'{self.socket}:/var/run/postgresql', IMAGE, '-c', 'listen_addresses=')
        for _ in range(300):
            if (self.quiet('pg_isready', '-q', '-U', 'postgres') == 0
                    and subprocess.run(['docker', 'exec', self.name, 'cat', '/proc/1/comm'], capture_output=True).stdout.strip() == b'postgres'):
                break
            time.sleep(.1)
        else:
            raise RuntimeError('database did not start')

    @staticmethod
    def docker(*args, input=None):
        p = subprocess.run(['docker', *args], input=input, capture_output=True)
        if p.returncode:
            raise RuntimeError(f'{args[0]} failed: ' + p.stderr.decode()[-400:])
        return p.stdout

    def quiet(self, *args):
        return subprocess.run(['docker', 'exec', self.name, *args], capture_output=True).returncode

    def admin(self, sql, db='jobwatch'):
        return self.docker('exec', '-i', self.name, 'psql', '-Xqv', 'ON_ERROR_STOP=1', '-U', 'postgres', '-d', db, input=sql.encode())

    def utility(self, db='jobwatch'):
        import database_backup

        def execute(args, *, input=None):
            p = subprocess.run(['docker', 'exec', '-i', '-e', 'PGUSER=jobwatch_migrator', '-e', 'PGDATABASE=' + db, self.name, *args], input=input, capture_output=True)
            if p.returncode:
                raise database_backup.BackupError('Disposable utility failed: ' + args[0])
            return p.stdout
        return execute

    def config(self, role='jobwatch_migrator', db='jobwatch'):
        from psycopg.conninfo import make_conninfo
        from jobwatch.postgres.connection import DatabaseConfig
        return DatabaseConfig(make_conninfo(host=str(self.socket), dbname=db, user=role), 'migration' if role in ('jobwatch_migrator', 'postgres') else 'runtime')

    def connect(self, role='jobwatch_migrator', db='jobwatch'):
        from jobwatch.postgres.connection import connect
        return connect(self.config(role, db))

    def remove(self):
        labels = json.loads(self.docker('inspect', self.name))[0]['Config']['Labels']
        assert labels.get('jobwatch.upgrade') == self.token
        self.docker('exec', '--user', 'root', self.name, 'chown', '-hR', f'{os.getuid()}:{os.getgid()}', '/var/run/postgresql')
        self.docker('rm', '-fv', self.name)


def release(work, ref):
    """A read-only export of an older commit."""
    path = work / ('release-' + ref[:7])
    path.mkdir()
    subprocess.run(['tar', '-x', '-C', str(path)], input=subprocess.check_output(['git', '-C', str(ROOT), 'archive', ref]), check=True)
    return path


def old_code(path, box, step, *extra, db='jobwatch'):
    """legacy_rows.py in a new process that can import only that release."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PG', 'AWS_', 'JOBWATCH_'))}
    env.update(PYTHONPATH=f'{path / "src"}:{path / "tests/postgres"}', PYTHONDONTWRITEBYTECODE='1', REHEARSAL_DATABASE=db)
    p = subprocess.run([sys.executable, '-P', str(HERE / 'legacy_rows.py'), step, box.name, str(box.socket), *map(str, extra)], env=env, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(f'{step} with {path.name} failed:\n' + p.stderr[-3000:])
    return json.loads(p.stdout.splitlines()[-1])


def picture(conn, columns=None):
    """Everything an upgrade could disturb: rows, sequences, definitions and effective privileges. `columns` limits rows to known columns."""
    from psycopg import sql
    q = lambda s, p=None: conn.execute(s, p).fetchall()
    out, columns = {}, columns or {}
    with conn.transaction():
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        conn.execute("SET LOCAL search_path=jobwatch,pg_catalog; SET LOCAL TimeZone='UTC'; SET LOCAL extra_float_digits=3")
        conn.execute("SET LOCAL statement_timeout='15min'; SET LOCAL idle_in_transaction_session_timeout='15min'")   # hashing a large table; upgrades keep the real limits
        found = {}
        for r in q("""SELECT c.relname,a.attname,format_type(a.atttypid,a.atttypmod) AS type,a.attnotnull,a.attgenerated,a.attidentity,
                pg_get_expr(d.adbin,d.adrelid) AS standard,a.attacl::text AS acl FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
                LEFT JOIN pg_attrdef d ON d.adrelid=c.oid AND d.adnum=a.attnum
                WHERE c.relnamespace='jobwatch'::regnamespace AND c.relkind='r' AND a.attnum>0 AND NOT a.attisdropped ORDER BY c.relname,a.attnum"""):
            found.setdefault(r['relname'], []).append(r['attname'])
            out['column', r['relname'], r['attname']] = tuple(r.values())[2:]
        for table, names in found.items():
            if table == 'schema_migrations':
                continue
            row = conn.execute(sql.SQL("""SELECT count(*) AS n,encode(sha256(convert_to(coalesce(string_agg(h,'' ORDER BY h),''),'UTF8')),'hex') AS digest FROM
                (SELECT encode(sha256(convert_to(to_jsonb(t)::text,'UTF8')),'hex') AS h FROM (SELECT {} FROM jobwatch.{}) t) x""").format(
                sql.SQL(',').join(map(sql.Identifier, columns.get(table, names))), sql.Identifier(table))).fetchone()
            out['rows', table] = (row['n'], row['digest'])
        for r in q("SELECT sequencename AS name FROM pg_sequences WHERE schemaname='jobwatch'"):
            out['sequence', r['name']] = tuple(conn.execute(sql.SQL('SELECT last_value,is_called FROM jobwatch.{}').format(sql.Identifier(r['name']))).fetchone().values())
        for kind, statement in {
                'constraint': "SELECT conrelid::regclass::text||'.'||conname AS name,pg_get_constraintdef(oid,true)||convalidated AS def FROM pg_constraint WHERE connamespace='jobwatch'::regnamespace",
                'index': "SELECT indexname AS name,indexdef AS def FROM pg_indexes WHERE schemaname='jobwatch'",
                'trigger': "SELECT tgrelid::regclass::text||'.'||tgname AS name,pg_get_triggerdef(t.oid)||tgenabled::text AS def FROM pg_trigger t JOIN pg_class c ON c.oid=tgrelid WHERE NOT tgisinternal AND c.relnamespace='jobwatch'::regnamespace",
                'view': "SELECT c.relname AS name,pg_get_viewdef(c.oid)||coalesce(c.relacl::text,'')||coalesce(c.reloptions::text,'') AS def FROM pg_class c WHERE relnamespace='jobwatch'::regnamespace AND relkind='v'",
                'table': "SELECT c.relname AS name,pg_get_userbyid(c.relowner)||coalesce(c.relacl::text,'')||c.relrowsecurity AS def FROM pg_class c WHERE relnamespace='jobwatch'::regnamespace AND relkind='r'",
                'function': "SELECT oid::regprocedure::text AS name,pg_get_functiondef(oid)||coalesce(proacl::text,'')||pg_get_userbyid(proowner) AS def FROM pg_proc WHERE pronamespace='jobwatch'::regnamespace AND prokind='f'"}.items():
            for r in q(statement):
                out[kind, r['name']] = sha256(r['def'].encode()).hexdigest()
        for r in q("""SELECT r.rolname AS role,c.relname AS name,p.priv,has_table_privilege(r.oid,c.oid,p.priv) AS whole,
                has_any_column_privilege(r.oid,c.oid,CASE WHEN p.priv IN ('DELETE','TRUNCATE') THEN 'SELECT' ELSE p.priv END) AS part
                FROM pg_class c CROSS JOIN pg_roles r CROSS JOIN (VALUES ('SELECT'),('INSERT'),('UPDATE'),('DELETE'),('TRUNCATE')) p(priv)
                WHERE c.relnamespace='jobwatch'::regnamespace AND c.relkind IN ('r','v') AND r.rolname=ANY(%s)""", (list(ROLES),)):
            level = 'all' if r['whole'] else 'some columns' if r['part'] and r['priv'] not in ('DELETE', 'TRUNCATE') else 'none'
            out['may', r['role'], r['priv'], r['name']] = level
    return out, found


def changes(before, after):
    """What an upgrade altered or removed, and how much it added. Additions of access count as changes only for objects that existed."""
    return {'altered': sorted(' '.join(k) for k in before if k in after and before[k] != after[k]),
            'removed': sorted(' '.join(k) for k in before if k not in after),
            'added': {kind: n for kind in ('rows', 'column', 'constraint', 'index', 'trigger', 'view', 'function', 'sequence')
                      if (n := sum(1 for k in after if k not in before and k[0] == kind))}}


def controls(box, db):
    """Small damage to a copy of the upgraded database. The comparison must name each one, or its silence elsewhere means nothing."""
    damage = {'rows posting_versions': "UPDATE jobwatch.posting_versions SET title=title||'.' WHERE id=(SELECT min(id::text)::uuid FROM jobwatch.posting_versions)",
              'may jobwatch_agent_readonly SELECT triage': 'GRANT SELECT (note) ON jobwatch.triage TO jobwatch_agent_readonly; GRANT SELECT ON jobwatch.triage TO jobwatch_agent_readonly',
              'column applications notes': 'GRANT SELECT (notes) ON jobwatch.applications TO jobwatch_agent_readonly',
              'sequence owner_audit_id_seq': "SELECT nextval('jobwatch.owner_audit_id_seq')",
              'constraint sources.sources_provider_check': 'ALTER TABLE jobwatch.sources DROP CONSTRAINT sources_provider_check',
              'trigger applications.audit_owner': 'ALTER TABLE jobwatch.applications DISABLE TRIGGER audit_owner'}
    out = {}
    with box.connect(db=db) as conn:
        before, _ = picture(conn)
        for name, statement in damage.items():
            conn.execute(statement)
            after, _ = picture(conn)
            found = changes(before, after)
            out[name], before = name in found['altered'] + found['removed'], after
    return out


def online_access(after, before):
    """New objects that a role other than the collector, owner and migrator can use."""
    return sorted(f'{k[1]} {k[2]} {k[3]}' for k, level in after.items() if k[0] == 'may' and level != 'none' and k not in before
                  and k[1] not in ('jobwatch_migrator', 'jobwatch_collector', 'jobwatch_owner'))


def failures(box, plan, baseline, known):
    """An upgrade that stops half-way must leave version 15 exactly as it was."""
    from jobwatch.postgres.migrate import Migration, MigrationError, migrate
    bad = lambda text: [*plan, Migration(plan[-1].version + 1, f'{plan[-1].version + 1:04d}_fault.sql', sha256(text.encode()).hexdigest(), text)]
    out = {}

    def attempt(name, work, holder=None):
        with box.connect() as conn:
            started = time.monotonic()
            try:
                migrate(conn, work)
                out[name] = 'NOT REFUSED'
            except MigrationError as exc:
                out[name] = {'message': str(exc), 'seconds': round(time.monotonic() - started, 1)}
        with box.connect() as conn:
            now, _ = picture(conn, known)
            versions = conn.execute('SELECT max(version) AS v FROM jobwatch.schema_migrations').fetchone()['v']
        out[name]['unchanged'] = now == baseline and versions == 15
    with box.connect() as conn, conn.transaction(force_rollback=True):   # what other sessions would have to wait for
        for m in plan[15:]:
            conn.execute(m.sql, prepare=False)
        out['locks on existing tables'] = {r['relname']: r['modes'] for r in conn.execute("""SELECT c.relname,array_agg(DISTINCT l.mode ORDER BY l.mode) AS modes
            FROM pg_locks l JOIN pg_class c ON c.oid=l.relation WHERE l.pid=pg_backend_pid() AND c.relkind='r' AND c.relname=ANY(%s)
            AND l.mode NOT IN ('AccessShareLock','RowShareLock','RowExclusiveLock') GROUP BY 1 ORDER BY 1""", (list(known),))}
    attempt('last migration fails', bad('SELECT 1/0;'))
    attempt('connection lost before commit', bad('SELECT pg_terminate_backend(pg_backend_pid());'))
    altered = plan[:]
    altered[4] = replace(plan[4], checksum='0' * 64)
    attempt('an applied file was edited', altered)
    with box.connect('jobwatch_owner') as reader, reader.transaction():   # an open session that has read a table which the upgrade alters
        # Each read takes the same AccessShareLock until the transaction ends.
        # Counting the Cartesian product timed out on a populated backup.
        for table in ("sources", "discovery_candidates", "collection_runs", "postings"):
            reader.execute("SELECT 1 FROM jobwatch." + table + " LIMIT 1").fetchone()
        attempt('an open session holds a table', plan)
    return out


def scheduler(box):
    """The scheduler's own wrapper, for the steps that need no network. Its log command is replaced; nothing leaves this machine."""
    import run_operation
    settings, lines = box.socket.parent / 'aws.json', []
    settings.write_text(json.dumps({'region': 'none', 'log_group': 'none', 'log_stream': 'none'}))

    def command(args, **kw):
        if args[0] == 'aws':
            lines.append(json.loads(json.loads(args[-1])[0]['message']))
            return subprocess.CompletedProcess(args, 0, '', '')
        unit = (ROOT / f'infra/aws/systemd/jobwatch-{step}.service').read_text()
        role = re.search(r'JOBWATCH_DATABASE_URL=[^\n]*user=(jobwatch_[a-z]+)', unit)[1]   # the identity this step has in production
        env = {'PATH': os.defpath, 'PYTHONPATH': str(ROOT / 'src'), 'PYTHONDONTWRITEBYTECODE': '1', 'JOBWATCH_DATABASE_URL': box.config(role).dsn}
        return subprocess.run([RELEASE_PYTHON, *args[1:]], env=env, **kw)
    with open(os.devnull, 'w') as quiet, contextlib.redirect_stdout(quiet):
        for step in ('auto-stage', 'auto-activate', 'auto-deactivation-report'):
            run_operation.run(step, config_path=settings, run_command=command)
    return {l['operation']: {k: v for k, v in l.items() if k in ('exit_code', 'summary_available', 'evaluated', 'staged_count', 'activated_count', 'flagged_count',
                             'identity_attention_count', 'deferral_reasons', 'flag_reasons')} for l in lines}


def captured(box, source):
    """The receipt-keeping collector on a legacy source: a new page, the same page again, an unchanged answer and different text under the same tag."""
    import httpx
    from jobwatch.postgres.publisher import Collector
    from legacy_rows import LAST, job
    collector = Collector(box.config('jobwatch_collector'), actor='collector:rehearsal')

    def answer(jobs, status=200):
        body = json.dumps({'jobs': jobs, 'meta': {'total': len(jobs)}}).encode() if status == 200 else b''
        return httpx.MockTransport(lambda _: httpx.Response(status, headers={'content-type': 'application/json', 'etag': '"one"'}, stream=httpx.ByteStream(body)))
    changed = [job(1, '<p>Required: 2:2</p><p>Application deadline: 30 November 2027</p>'), *LAST[1:]]
    return [collector.collect_source_captured(source, transport=t)[1] for t in (answer(LAST), answer(LAST), answer([], 304), answer(changed))]


def use_new_release(box, legacy_key):
    """The new release on the upgraded legacy rows: replay, changes, owner and agent interfaces, scheduler steps and new tables."""
    from jobwatch.analysis.postgres import analyse_retained_version
    from jobwatch.discovery.employer_seeds import candidate_from_row
    from jobwatch.discovery.focused import Crawler
    from jobwatch.postgres.collection import fetch
    from jobwatch.postgres.employer_registration import register_candidate, review_registration
    from jobwatch.postgres.evidence_tools import EvidenceTools
    from jobwatch.postgres.focused_discovery import Store, discovery_plan
    from jobwatch.postgres.migrate import migrate
    from jobwatch.postgres.owner_tools import OwnerTools
    from jobwatch.postgres.publisher import Collector, CollectionError
    from jobwatch.postgres.read_tools import ReadTools
    from jobwatch.postgres.source_registration import route_registration
    from legacy_rows import HOSTILE, LAST, NOTE, feed, job, lever_pages
    from test_focused_discovery import Scorer, Transport, response
    out, one = {}, lambda sql, *p: next(iter(admin.execute(sql, p).fetchone().values()))
    admin = box.connect()
    out['second upgrade'] = migrate(admin)
    collector = Collector(box.config('jobwatch_collector'), actor='collector:rehearsal')
    sid = one("SELECT id FROM jobwatch.sources WHERE provider='greenhouse' AND board='test'")
    counts = lambda: (one('SELECT count(*) FROM jobwatch.posting_versions'), one('SELECT count(*) FROM jobwatch.posting_events'))
    state = lambda i: one('SELECT status FROM jobwatch.postings WHERE posting_key=%s', f'greenhouse:test:{i}')
    revision = one('SELECT processing_revision FROM jobwatch.sources WHERE id=%s', sid)
    advance = {} if revision == collector.processing.revision else {'advance_from': revision}
    before = counts()
    collector.publish(fetch(collector.register(sid, **advance), collector.processing, get_json=feed(*LAST)))
    out['the last legacy feed again adds (versions, events)'] = [a - b for a, b in zip(counts(), before)]
    before = counts()
    collector.publish(fetch(collector.register(sid), collector.processing, get_json=feed(job(1, 'Wording C'), job(4, HOSTILE))))
    out['a changed feed adds (versions, events)'] = [a - b for a, b in zip(counts(), before)]
    out['states after it'] = {i: state(i) for i in (1, 2, 4)}
    try:
        collector.collect_source(sid, get_json=lambda _: {'jobs': 'broken'}, pause=lambda _: None)
    except CollectionError as exc:
        out['broken feed'] = [exc.outcome, state(1)]
    lever = one("SELECT id FROM jobwatch.sources WHERE provider='lever' AND board='stalis'")
    collector.collect_source(lever, get_json=lever_pages(2), pause=lambda _: None)
    out['posting missing from a paged feed stays'] = one("SELECT status FROM jobwatch.postings WHERE posting_key='lever:stalis:l1'")

    out['captured collection'] = captured(box, sid)
    out['receipts'] = {t: one(f'SELECT count(*) FROM jobwatch.{t}') for t in ('fetch_attempts', 'payloads', 'captured_representations', 'listing_observations')}

    # Interfaces of the online roles.
    evidence = EvidenceTools(box.config('jobwatch_agent_evidence'))
    observed = admin.execute("SELECT observed_at,claim_summary,source_url FROM jobwatch.agent_evidence_observations WHERE idempotency_key='fixture-claim-1'").fetchone()
    submit = lambda wording: evidence.call('submit_public_observation', dict(kind='deadline_wording', logical_contributor='agent-fixture', posting_key=legacy_key,
        observed_at=observed['observed_at'].isoformat(), source_url=observed['source_url'], claim_summary=observed['claim_summary'], observed_wording=wording,
        idempotency_key='fixture-claim-1'))
    before = one('SELECT count(*) FROM jobwatch.agent_evidence_observations')
    out['agent replay across the upgrade'] = [submit(HOSTILE)['ok'], submit('Apply by 1 March 2027').get('error', {}).get('code'),
                                              one('SELECT count(*) FROM jobwatch.agent_evidence_observations') - before]
    out['hostile wording changed no board'] = one("SELECT count(*) FROM jobwatch.discovered_boards WHERE identity_status='verified_official_link'") == 3
    owner = OwnerTools(box.config('jobwatch_agent_owner'))
    p = owner.call('prepare_owner_change', {'recipe': 'update_stage', 'values': {'job_key': legacy_key, 'stage': 'interview'}})
    r = owner.call('commit_owner_change', {'change_id': p['data']['change_id'], 'review': p['data']['review']}) if p['ok'] else p
    out['owner change on a legacy application'] = r['ok'] or r
    read = ReadTools(box.config('jobwatch_agent_readonly'), shared=True)
    query = lambda sql: read.call('sql_query', {'sql': sql, 'limit': 5})
    answers = {'schema': read.call('sql_schema', {}), 'search': read.call('search', {'query': 'Python', 'limit': 5}),
               'daily report': read.call('run_report', {'kind': 'daily'}), 'postings': query('SELECT count(*) AS n FROM jobwatch.postings'),
               'leads': query('SELECT * FROM jobwatch.agent_leads'), 'private notes': query('SELECT notes FROM jobwatch.applications'),
               'new tables': query('SELECT count(*) FROM jobwatch.employer_registration_reviews'),
               'a write': query('DELETE FROM jobwatch.postings RETURNING 1')}
    out['read interface'] = {k: 'ok' if a.get('ok') else a.get('error', {}).get('code') for k, a in answers.items()}
    out['private text in read answers'] = [k for k, a in answers.items() if NOTE in json.dumps(a, default=str)]

    out['scheduler steps'] = scheduler(box)

    # Fill the new tables from legacy rows and synthetic pages.
    legacy = [r['id'] for r in admin.execute("""SELECT v.id FROM jobwatch.posting_versions v JOIN jobwatch.postings p ON p.current_version_id=v.id
        WHERE v.origin='collector' AND (v.posting_key NOT LIKE 'lever:%' OR v.posting_key='lever:stalis:l1') ORDER BY v.id""")]
    reports = [analyse_retained_version(collector, v) for v in legacy]
    out['legacy versions analysed'] = [len(reports), sum(bool(r['failures']) for r in reports)]
    again = [analyse_retained_version(collector, v) for v in legacy]
    out['claims found in them'] = one('SELECT count(*) FROM jobwatch.research_listing_claims')
    out['analysed again'] = sum(e['outcome'] == 'executed' for r in again for e in r['executions'])
    ashby = 'https://jobs.ashbyhq.com/'
    row = lambda i, name: candidate_from_row('ats_companies', {'name': name, 'ats': 'ashby', 'slug': f'board{i}', 'url': f'{ashby}board{i}'}, source_uri='https://list.example/',
                                             snapshot_sha256='0' * 64, row_locator=str(i), observed_at=datetime(2026, 12, 20, tzinfo=timezone.utc))
    employer = one("SELECT id FROM jobwatch.employers WHERE slug='stalis'")
    with box.connect('jobwatch_collector') as conn:
        ids = [register_candidate(conn, row(i, name), actor='fixture:rehearsal')[0] for i, name in enumerate(('Stalis', 'Stalis Labs', 'Other'))]
        again = register_candidate(conn, row(0, 'Stalis'), actor='fixture:rehearsal')[0]
        for i in ids:
            route_registration(conn, i)
    out['registration replay kept its identity'] = again == ids[0]
    with box.connect('jobwatch_owner') as conn:
        review = lambda i, status, expected=None: review_registration(conn, i, employer_id=employer if status == 'accepted' else None, status=status, reason='Synthetic',
                                                                      actor='fixture:owner', expected_review_id=expected)
        first = review(ids[0], 'accepted')
        review(ids[0], 'disputed', first)
        review(ids[1], 'accepted')
        review(ids[2], 'rejected')
    none, site = response(b'', status=404), 'https://stalis.example/'
    with box.connect('jobwatch_collector') as conn:
        store = Store(conn, actor='fixture:rehearsal')
        Crawler(discovery_plan(conn, employer), store, Transport({site + 'robots.txt': none, ashby + 'robots.txt': none,
            site: response(b'<a href="https://jobs.ashbyhq.com/stalis">Jobs</a>'), ashby + 'stalis': response(b'{"publicWebsite":"https://stalis.example"}')}),
            Scorer(), sleep=lambda _: None).run()
    admin.close()
    return out


def recovery(work, source, target, use=True):
    """Back up with this checkout, restore into a server that has never seen the database, then use it."""
    import database_backup as b
    from jobwatch.postgres.collection import fetch
    from jobwatch.postgres.migrate import migrate
    from jobwatch.postgres.publisher import Collector
    from legacy_rows import feed, job
    archive, out = work / 'upgraded.dump', {}
    with source.connect() as conn:
        before, _ = picture(conn)
        manifest = b.backup(conn, archive, execute=source.utility())
    tables = manifest['fingerprint']['tables']
    out['backup'] = {'mode': manifest['fingerprint_mode'], 'tables': len(tables), 'nonempty': sum(t['count'] > 0 for t in tables.values()),
                     'rows': sum(t['count'] for t in tables.values()), 'empty': sorted(t for t, v in tables.items() if not v['count'])}
    empty_target(target)
    with target.connect('postgres') as conn:
        b.prepare_recovery_roles(conn, manifest)
    with target.connect() as conn:
        out['restored exactly'] = b.restore(conn, archive, manifest, execute=target.utility())['exact_rows_schema_and_sequences']
        after, _ = picture(conn)
        out['differences'] = {k: v for k, v in changes(before, after).items() if v}
        try:
            b.restore(conn, archive, manifest, execute=target.utility())
        except b.BackupError as exc:
            out['second restore'] = str(exc)
        out['migrations pending'] = migrate(conn)
        if not use:
            return out
        sid = conn.execute("SELECT id FROM jobwatch.sources WHERE provider='greenhouse' AND board='test'").fetchone()['id']
    collector = Collector(target.config('jobwatch_collector'), actor='collector:rehearsal')
    out['collection continues'] = collector.publish(fetch(collector.register(sid), collector.processing, get_json=feed(job(1, 'Wording D'), job(9, 'New role'))))
    damaged = work / 'damaged.dump'
    damaged.write_bytes(archive.read_bytes()[:-1] + b'x')
    with target.connect() as conn:
        try:
            b.restore(conn, damaged, manifest, execute=target.utility())
        except b.BackupError as exc:
            out['damaged archive'] = str(exc)
    return out


def return_to_backup(work, box, archive, manifest, last_id):
    """The runbook's last resort: restore the backup from before the upgrade beside the live database, then swap their names."""
    import database_backup as b
    out = {}
    empty_target(box, 'jobwatch_recovery')
    with box.connect('postgres', 'jobwatch_recovery') as conn:
        b.prepare_recovery_roles(conn, manifest)
    with box.connect(db='jobwatch_recovery') as conn:
        out['restored exactly'] = b.restore(conn, archive, manifest, execute=box.utility('jobwatch_recovery'))['exact_rows_schema_and_sequences']
    with box.connect() as conn:
        out['owner changes to repeat'] = conn.execute(CHANGES, (last_id,)).fetchall()
    box.admin('ALTER DATABASE jobwatch RENAME TO jobwatch_failed; ALTER DATABASE jobwatch_recovery RENAME TO jobwatch;', 'postgres')
    with box.connect() as conn:
        out['version'] = conn.execute('SELECT max(version) AS v FROM jobwatch.schema_migrations').fetchone()['v']
        out['settings follow the name'] = b.security_snapshot(conn) == manifest['security_requirements']
    out['old release'] = old_code(work / f'release-{MAIN[:7]}', box, 'use', '-')
    out['old release backs up'] = old_code(work / f'release-{MAIN[:7]}', box, 'backup', work / 'returned.dump', work / f'release-{MAIN[:7]}')['mode']
    with box.connect(db='jobwatch_failed') as conn:
        out['the failed database is kept'] = conn.execute('SELECT max(version) AS v FROM jobwatch.schema_migrations').fetchone()['v']
    return out


def proposed_history(work, box):
    """The proposed identity history on the same rows, with its own backup and restore. It is not one of the packaged migrations."""
    import database_backup as b
    from jobwatch.postgres.employer_registration import review_registration
    from jobwatch.postgres.identity_history import IDENTITY_TABLES
    from jobwatch.postgres.migrate import migrate
    from test_identity_history import adopted, with_proposal
    archive, plan = work / 'history.dump', with_proposal()
    with box.connect() as conn:
        before, columns = picture(conn)
        out = {'applied': migrate(conn, plan), 'again': migrate(conn, plan)}
        after, _ = picture(conn, columns)
        out.update(changes(before, after))
        out['new access for online roles'] = online_access(after, before)
        try:
            conn.execute('DELETE FROM jobwatch.employer_registration_reviews')
            out['reviews can be deleted'] = True
        except Exception as exc:
            out['reviews can be deleted'] = type(exc).__name__
        registration, employer, last = conn.execute("""SELECT registration,employer,review_id FROM jobwatch.employer_registration_reviews x WHERE status='accepted'
            AND review_id=(SELECT max(review_id) FROM jobwatch.employer_registration_reviews y WHERE y.registration=x.registration)""").fetchone().values()
    with box.connect('jobwatch_owner') as conn:
        review_registration(conn, registration, employer_id=employer, status='accepted', reason='Synthetic', actor='fixture:owner', expected_review_id=last)
        out['audited reviews'] = conn.execute("SELECT count(*) AS n FROM jobwatch.owner_audit WHERE table_name='employer_registration_reviews'").fetchone()['n']
    with contextlib.ExitStack() as stack:
        for change in adopted():
            stack.enter_context(change)
        with box.connect() as conn:
            manifest = b.backup(conn, archive, execute=box.utility())
        empty_target(box, 'history')
        with box.connect('postgres', 'history') as conn:
            b.prepare_recovery_roles(conn, manifest)
        with box.connect(db='history') as conn:
            out['restored exactly'] = b.restore(conn, archive, manifest, execute=box.utility('history'))['exact_rows_schema_and_sequences']
        out['covered tables'] = sorted(set(IDENTITY_TABLES) & set(manifest['fingerprint']['tables']))
    return out


def proposed_analysis(work, box):
    """Exercise the separate grants and restore the resulting backup exactly."""
    import database_backup as b
    from jobwatch.analysis.postgres import analyse_retained_version
    from jobwatch.postgres.migrate import migrate
    from jobwatch.postgres.publisher import Collector
    proposals = ROOT / 'sql/postgresql/proposals'
    archive = work / 'analysis.dump'
    empty_target(box)
    baseline = work / 'upgraded.dump'
    manifest = json.loads(baseline.with_suffix('.json').read_text())
    with box.connect('postgres') as admin:
        b.prepare_recovery_roles(admin, manifest)
    with box.connect() as conn:
        b.restore(conn, baseline, manifest, execute=box.utility())
        before, _ = picture(conn)
        out = {'again': migrate(conn)}
        vid = conn.execute("""SELECT current_version_id FROM jobwatch.postings
                              WHERE provider='greenhouse' AND native_id='1' AND board='test'""").fetchone()['current_version_id']
    collector = Collector(box.config('jobwatch_collector'), actor='collector:rehearsal')
    result = analyse_retained_version(collector, vid, outputs=('conditions',))
    if result['failures']:
        raise ValueError('analysis failed')
    with box.connect() as conn:
        conn.execute((proposals / 'condition_research_access.sql').read_text())
        conn.execute((proposals / 'condition_research_access.sql').read_text())
        after, _ = picture(conn)
        out['grants'] = sorted(' '.join(k[1:]) for k in after if k[0] == 'may' and after[k] != before[k])
        expected = {f'{role} SELECT research_condition_{name}' for role in ('jobwatch_chat_readonly', 'jobwatch_agent_readonly')
                    for name in ('analysis', 'claims', 'support', 'state')}
        if set(out['grants']) != expected or any(after['may', role, 'SELECT', name] != 'all'
                for role, _, name in (item.split() for item in expected)):
            raise ValueError('unexpected grant scope')
        manifest = b.backup(conn, archive, execute=box.utility())
        empty_target(box, 'analysis')
        with box.connect('postgres', 'analysis') as admin:
            b.prepare_recovery_roles(admin, manifest)
        with box.connect(db='analysis') as fresh:
            out['restored exactly'] = b.restore(fresh, archive, manifest, execute=box.utility('analysis'))['exact_rows_schema_and_sequences']
            out['again'] += migrate(fresh)
    from jobwatch.postgres.read_tools import ReadTools
    queries = (proposals / 'condition_queries.sql').read_text().split(';')
    out['reads'] = {}
    for role in ('jobwatch_chat_readonly', 'jobwatch_agent_readonly'):
        with box.connect(role) as conn:
            for name in ('condition_state', 'condition_claims', 'condition_support', 'condition_analysis'):
                conn.execute('SELECT * FROM jobwatch.research_' + name + ' LIMIT 1').fetchall()
            if conn.execute("SELECT has_table_privilege(current_user,'jobwatch.payloads','SELECT') AS ok").fetchone()['ok']:
                raise ValueError('unexpected payload access')
            tools = ReadTools(box.config(role), shared=role == 'jobwatch_agent_readonly')
            overview = tools.call('sql_schema', {})
            if not overview['ok']:
                raise ValueError('schema overview exceeds the agent contract')
            out['reads'][role] = len(json.dumps(overview).encode())
            for i in (1, 2):
                parameters = [str(vid)] if i != 2 else [str(vid), '2030-01-01', '2030-01-01']
                answer = tools.call('sql_query', {'sql': queries[i].strip(), 'limit': 20, 'parameters': parameters})
                if not answer['ok']:
                    raise ValueError('agent query failed: ' + str(answer.get('error')))
    return out


def empty_target(box, db='jobwatch'):
    box.admin(f'CREATE DATABASE {db};', 'postgres')
    box.admin((ROOT / 'sql/postgresql/vector_extension.sql').read_text(), db)
    box.admin(f'REVOKE CREATE ON SCHEMA public FROM PUBLIC; REVOKE CREATE ON DATABASE {db} FROM PUBLIC;', db)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('--archive', type=Path, help='a downloaded backup to use instead of the synthetic one')
    p.add_argument('--manifest', type=Path)
    p.add_argument('--release-python', default=sys.executable, help='interpreter for the scheduler steps, with only the packages of a release')
    p.add_argument('--from-23', action='store_true', help='rehearse 0024 on an existing disposable v23 backup')
    p.add_argument('--keep', action='store_true', help='leave the containers running for inspection')
    a = p.parse_args()
    global RELEASE_PYTHON
    RELEASE_PYTHON = a.release_python
    if a.from_23 and not a.archive:
        p.error('--from-23 requires a v23 backup and manifest')
    if bool(a.archive) != bool(a.manifest):
        p.error('--archive and --manifest belong together')
    context = json.loads(subprocess.check_output(['docker', 'context', 'inspect']))[0]
    if not context['Endpoints']['docker']['Host'].startswith('unix://'):
        raise SystemExit('a local Docker engine is required')
    if os.environ.get('DOCKER_HOST', 'unix://').split('://')[0] != 'unix':
        raise SystemExit('a local Docker engine is required')
    os.umask(0o077)
    a.work.mkdir(mode=0o700, parents=True)
    work = a.work.resolve()
    sys.path.insert(0, str(HERE))
    import database_backup as b
    from jobwatch.postgres.migrate import load_migrations, migrate
    started, report, boxes = time.monotonic(), {'commit': subprocess.check_output(['git', '-C', str(ROOT), 'describe', '--always', '--dirty', '--abbrev=40'], text=True).strip(),
                                               'started': datetime.now(timezone.utc).isoformat(timespec='seconds')}, []
    plan, seconds = load_migrations(), {}

    def timed(name, work):
        t = time.monotonic()
        report[name] = work()
        seconds[name] = round(time.monotonic() - t, 1)
        return report[name]
    try:
        with ThreadPoolExecutor(4) as pool:
            waiting = [pool.submit(Box, work, n) for n in (('upgrade', 'recovery') if a.archive else ('old', 'upgrade', 'recovery'))]
            exports = {} if a.archive else {ref: pool.submit(release, work, ref) for ref in (MAIN, *(s[1] for s in STAGES))}
            for w in waiting:
                boxes.append(w.result())
            releases = {ref: e.result() for ref, e in exports.items()}
        *_, new, spare = boxes

        archive, original, columns = a.archive, None, None
        if not a.archive:
            old, legacy = boxes[0], releases[MAIN]
            # Version 15 as the old release makes it.
            old.admin('CREATE DATABASE jobwatch;', 'postgres')
            scripts = lambda names: [old.admin((legacy / f'sql/postgresql/{n}.sql').read_text()) for n in names]
            scripts(BEFORE)
            timed('migrations of the old release', lambda: len(old_code(legacy, old, 'migrate', '-')))
            scripts(AFTER)
            old.admin('GRANT CONNECT ON DATABASE jobwatch TO jobwatch_agent_evidence,jobwatch_corroborator;')
            timed('legacy rows', lambda: old_code(legacy, old, 'populate', '-'))
            archive = work / 'legacy.dump'
            timed('legacy backup', lambda: old_code(legacy, old, 'backup', archive, legacy))
            with old.connect() as conn:
                original, columns = picture(conn)
            legacy_key = [r for r in old.admin("SELECT job_key FROM jobwatch.applications WHERE posting_key LIKE 'workable:%'").decode().split() if r.startswith('workable:')][0]
            report['legacy content'] = {t[1]: v[0] for t, v in original.items() if t[0] == 'rows'}

        # Recovery of that backup by the new code, without changing it.
        manifest = json.loads((a.manifest or archive.with_suffix('.json')).read_text())

        def restore_old():
            empty_target(new)
            with new.connect('postgres') as conn:
                b.prepare_recovery_roles(conn, manifest)
            with new.connect() as conn:
                result = b.restore(conn, archive, manifest, execute=new.utility())
                same, _ = picture(conn, columns)
                try:
                    b.backup(conn, work / 'refused.dump', execute=new.utility())
                    early = 'NOT REFUSED'
                except b.BackupError as exc:
                    early = str(exc)
            return {'exact': result['exact_rows_schema_and_sequences'], 'differences': {k: v for k, v in changes(original or same, same).items() if v},
                    'new release refuses to back up version 23' if a.from_23 else 'new release refuses to back up version 15': early}
        timed('legacy backup restored by this release', restore_old)
        with new.connect() as conn:
            applied = conn.execute('SELECT max(version) AS v FROM jobwatch.schema_migrations').fetchone()['v']
        if a.from_23:
            if applied != 23 or len(plan) != 24:
                raise SystemExit('Expected v23 input and packaged migration 0024')
            with new.connect() as conn:
                before, columns = picture(conn)
                report['rows'] = sum(v[0] for k,v in before.items() if k[0] == 'rows')
                report['applied'] = timed('migration 0024', lambda: migrate(conn, plan))
                after, _ = picture(conn, columns)
                report['changes'] = changes(before, after)
                report['new online access'] = online_access(after, before)
            rec = timed('recovery of the upgraded database', lambda: recovery(work, new, spare, use=False))
            expected = ['column condition_claims modality', 'may jobwatch_collector INSERT condition_claims', 'table condition_claims']
            report['problems'] = []
            initial = report['legacy backup restored by this release']
            if not initial['exact'] or initial['differences'] or initial['new release refuses to back up version 23'] == 'NOT REFUSED':
                report['problems'].append('v23 restore or prefix guard')
            if report['changes']['altered'] != expected or report['changes']['removed'] or report['new online access']:
                report['problems'].append('unexpected changes to v23')
            if not rec['restored exactly'] or rec['differences'] or rec['migrations pending'] or 'fresh' not in rec['second restore']:
                report['problems'].append('recovery')
            return finish(report, seconds, started, work)
        if applied != 15:
            raise SystemExit(f'this rehearsal starts at version 15; the backup has {applied}')
        with new.connect() as conn:
            baseline, columns = picture(conn, columns)
        report['rows'] = sum(v[0] for k, v in baseline.items() if k[0] == 'rows')
        timed('interrupted upgrades', lambda: failures(new, plan, baseline, columns))

        # One stage at a time.
        def staged():
            stages, tables, previous = {}, {}, baseline
            for number, ref, version in STAGES:
                t = time.monotonic()
                with new.connect() as conn:
                    applied = migrate(conn, plan[:version])
                    took = round(time.monotonic() - t, 2)
                    now, _ = picture(conn, columns)
                stages[f'#{number}'] = {'applied': [m[:4] for m in applied], 'seconds': took, **changes(previous, now), 'against version 15': changes(baseline, now)['altered'],
                                        'new access for online roles': online_access(now, previous)}
                if not a.archive:
                    new.admin(f'CREATE DATABASE stage{number} TEMPLATE jobwatch;', 'postgres')
                tables[number] = {k[1] for k in now if k[0] == 'rows'}
                previous = now

            def own_backup(number, ref):
                """The backup tool shipped with a stage, on a copy of that stage, before and after a new table gets its first row."""
                tool, db, own = releases[ref], f'stage{number}', {}
                for when in ('new tables empty', 'one new row'):
                    m = old_code(tool, new, 'backup', work / f'{db}-{when[:3]}.dump', tool, db=db)
                    own[when] = m.get('refused') or f'{len(tables[number] - set(m["tables"]))} tables not covered by its manifest'
                    with new.connect(db=db) as conn:
                        conn.execute("INSERT INTO jobwatch.payloads VALUES (encode(sha256('x'::bytea),'hex'),1,'x') ON CONFLICT DO NOTHING")
                return own
            with new.connect() as conn:
                applied = migrate(conn, plan)
                final, _ = picture(conn, columns)
            stages['#16'] = {'applied': [m[:4] for m in applied], **changes(previous, final),
                             'against version 15': changes(baseline, final)['altered'],
                             'new access for online roles': online_access(final, previous)}
            if a.archive:
                return stages
            with ThreadPoolExecutor(3) as pool:
                for (number, *_), own in zip(STAGES, pool.map(lambda s: own_backup(*s[:2]), STAGES)):
                    stages[f'#{number}']['its own backup'] = own
            report['damage the comparison must notice'] = controls(new, 'stage13')
            return stages
        timed('staged upgrade', staged)

        if a.archive:
            timed('recovery of the upgraded database', lambda: recovery(work, new, spare, use=False))
            report['problems'] = problems(report)
            return finish(report, seconds, started, work)

        # Old release on the new schema, before the new release has written anything.
        def mixed():
            old_on_new = {**old_code(legacy, new, 'use', '-'), 'backup': old_code(legacy, new, 'backup', work / 'old-on-new.dump', legacy)}
            return {'old release, new schema': old_on_new, 'new release, version 15': old_code(ROOT, old, 'use', '-'), 'its scheduler steps': scheduler(old)}
        timed('mixed releases', mixed)
        timed('new release on the upgraded rows', lambda: use_new_release(new, legacy_key))
        timed('recovery of the upgraded database', lambda: recovery(work, new, spare))
        trial = Box(work, 'analysis')
        boxes.append(trial)
        timed('condition grants', lambda: proposed_analysis(work, trial))
        # Identity history remains a separate trial after the packaged migrations.
        timed('proposed identity history', lambda: proposed_history(work, spare))
        timed('return to the backup on the same server', lambda: return_to_backup(work, new, archive, manifest, original['sequence', 'owner_audit_id_seq'][0]))
        report['problems'] = problems(report)
    finally:
        for box in boxes if not a.keep else ():
            box.remove()
    return finish(report, seconds, started, work)


def finish(report, seconds, started, work):
    report['seconds'] = {**seconds, 'total': round(time.monotonic() - started, 1)}
    text = json.dumps(report, indent=1, default=str)
    (work / 'report.json').write_text(text + '\n')
    print(text)
    return 1 if report['problems'] else 0


WIDENED = ['constraint discovered_boards.discovered_boards_board_key_check', 'constraint discovered_boards.discovered_boards_provider_check',
           'constraint sources.sources_provider_check']   # 0022 accepts more providers; nothing else of version 15 may change


def mixed(steps):
    """What did not work, from legacy_rows.use()."""
    return {k: 'refused' if isinstance(v, dict) else v for k, v in steps.items() if v not in (True, 0, 'published')}


def problems(r):
    """Every expectation of this rehearsal. An empty list is the pass condition; mixed releases are reported, not judged."""
    bad = lambda name, ok: [] if ok else [name]
    stages, rec, old = r['staged upgrade'], r['recovery of the upgraded database'], r['legacy backup restored by this release']
    found = [*bad('legacy restore', old['exact'] and not old['differences'] and 'NOT' not in old['new release refuses to back up version 15']),
             *bad('interrupted upgrade changed something', all(v != 'NOT REFUSED' and v['unchanged'] for k, v in r['interrupted upgrades'].items() if not k.startswith('locks'))),
             *(f'{n} changed version 15: {s["against version 15"]} {s["removed"]}' for n, s in stages.items()
               if s['removed'] or s['against version 15'] != (WIDENED if int(n[1:]) >= 12 else [])),
             *(f'{n} gives online roles access' for n, s in stages.items() if s['new access for online roles']),
             *bad('recovery', rec['restored exactly'] and not rec['differences'] and rec['migrations pending'] == [] and 'fresh' in rec['second restore'])]
    if 'legacy content' not in r:   # a real backup: nothing below was run
        return found
    new, history, back = r['new release on the upgraded rows'], r['proposed identity history'], r['return to the backup on the same server']
    empty, reads = [t for t, n in r['legacy content'].items() if not n], new['read interface']
    return [*found,
            *bad('the comparison missed damage', all(r['damage the comparison must notice'].values())),
            *bad('legacy tables left empty: ' + ', '.join(empty), not empty),
            *bad('replay', new['the last legacy feed again adds (versions, events)'] == [0, 0] and new['second upgrade'] == [] and new['analysed again'] == 0),
            *bad('states', new['states after it'] == {1: 'listed', 2: 'not_seen', 4: 'listed'} and new['posting missing from a paged feed stays'] == 'listed'
                 and new['broken feed'] == ['failed', 'listed']),
            *bad('agent replay', new['agent replay across the upgrade'] == [True, 'idempotency_conflict', 0]),
            *bad('read interface', not new['private text in read answers'] and all(reads[k] == 'ok' for k in ('schema', 'search', 'daily report', 'postings', 'leads'))
                 and all(reads[k] == 'permission_denied' for k in ('private notes', 'new tables')) and reads['a write'] != 'ok'),
            *bad('scheduler', len(new['scheduler steps']) == 3 and all(s['exit_code'] == 0 for s in new['scheduler steps'].values())),
            *bad('claims', new['claims found in them'] > 0),
            *bad('old release on the new schema: ' + json.dumps(mixed(r['mixed releases']['old release, new schema'])),
                 mixed(r['mixed releases']['old release, new schema']) == {'schema of all tables': 'response_too_large', 'backup': 'refused'}),
            *bad('new release on version 15: ' + json.dumps(mixed(r['mixed releases']['new release, version 15'])),
                 not mixed(r['mixed releases']['new release, version 15'])),
            *bad('proposed history', not history['altered'] and not history['removed'] and not history['new access for online roles'] and history['restored exactly']
                 and history['again'] == [] and history['reviews can be deleted'] == 'ObjectNotInPrerequisiteState' and history['audited reviews'] == 1
                 and len(history['covered tables']) == 4),
            *bad('condition grants', r['condition grants']['restored exactly']
                 and not r['condition grants']['again']),
            *bad('collection after recovery', rec['collection continues'] == 'published'),
            *bad('return to the backup', back['restored exactly'] and back['version'] == 15 and back['settings follow the name'] and not mixed(back['old release'])
                 and back['owner changes to repeat'] != [] and back['the failed database is kept'] == 24)]


if __name__ == '__main__':
    raise SystemExit(main())
