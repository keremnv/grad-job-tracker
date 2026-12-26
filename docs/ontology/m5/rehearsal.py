"""Historical-replay rehearsal on a disposable restore of PUBLIC posting evidence. Never a production target.

  restore  BACKUP.dump MANIFEST.json   network-less container, original roles, grants and foreign keys, then migrations
  freeze                               nested manifests: 100 diverse, 1,000, every retained version
  run      STAGE [--grades JSON]       replay a manifest as jobwatch_collector and measure it
  queries                              time the research projections as jobwatch_owner

Everything is written below --work (private, outside Git). Only counts, sizes, digests and timings are printed.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from hashlib import md5, sha256
import json
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'infra/aws/scripts'))
from jobwatch.postgres.connection import DatabaseConfig, connect  # noqa: E402

IMAGE = 'jobwatch-postgres-vector:17.11-0.8.7'
NAME = 'jobwatch-m5-rehearsal'
LABEL = 'jobwatch.m5-rehearsal=1'
# Owner tables, leads, audit rows, agent submissions and discovery tables stay empty.
PUBLIC = ('schema_migrations', 'employers', 'sources', 'collection_runs', 'postings', 'posting_versions', 'posting_events')


def config(work, user):
    # Unix socket only: the container has no network, so no other database can be reached by mistake.
    dsn = f"host={(work / 'sock').resolve()} dbname=jobwatch user={user}"
    return DatabaseConfig(dsn, purpose='migration' if user == 'jobwatch_migrator' else 'runtime', statement_timeout_ms=300_000)


def table_digests(conn, tables):
    """Same row digests as the production backup manifest, so a restore can be compared with it."""
    from database_backup import digest, primitive
    out = {}
    for t in tables:
        rows = []
        with conn.transaction(), conn.cursor(name='fp_' + t) as cur:
            cur.itersize = 200
            cur.execute('SELECT * FROM jobwatch.' + t)
            rows = sorted(digest(primitive(r)) for r in cur)
        out[t] = {'count': len(rows), 'sha256': digest(rows)}
    return out


def docker(*args, **kw):
    return subprocess.run(['docker', *map(str, args)], check=True, text=True, **kw)


def restore(work, dump, manifest):
    from jobwatch.postgres.migrate import migrate
    m = json.loads(manifest.read_text())
    if sha256(dump.read_bytes()).hexdigest() != m['archive_sha256']:
        raise SystemExit('Backup does not match its manifest')
    sock = work / 'sock'
    sock.mkdir(mode=0o777)
    sock.chmod(0o777)   # the parent directory stays private
    docker('run', '-d', '--pull', 'never', '--name', NAME, '--label', LABEL, '--network', 'none', '--shm-size', '256m',
           '-e', 'POSTGRES_HOST_AUTH_METHOD=trust', '-v', f'{dump.resolve()}:/b.dump:ro', '-v', f'{sock.resolve()}:/var/run/postgresql',
           IMAGE, stdout=subprocess.DEVNULL)
    for _ in range(120):
        if subprocess.run(['docker', 'exec', NAME, 'pg_isready', '-q', '-h', '127.0.0.1', '-U', 'postgres']).returncode == 0:
            break
        time.sleep(.5)
    roles = '\n'.join(f'CREATE ROLE {r["rolname"]} LOGIN;' for r in m['security_requirements']['roles'] if r['rolname'].startswith('jobwatch_'))
    sql = lambda db, text: docker('exec', '-i', NAME, 'psql', '-Xqv', 'ON_ERROR_STOP=1', '-U', 'postgres', '-d', db, input=text)
    sql('postgres', roles + '\nCREATE DATABASE jobwatch;\n')
    sql('jobwatch', 'CREATE EXTENSION vector WITH SCHEMA public; GRANT CREATE ON DATABASE jobwatch TO jobwatch_migrator;')
    toc = docker('exec', NAME, 'pg_restore', '-l', '/b.dump', stdout=subprocess.PIPE).stdout.splitlines()
    keep = [x for x in toc if ' EXTENSION ' not in x and (' TABLE DATA ' not in x or x.split()[6] in PUBLIC)]
    docker('exec', '-i', NAME, 'sh', '-c', 'cat > /tmp/toc', input='\n'.join(keep) + '\n')
    docker('exec', NAME, 'pg_restore', '--exit-on-error', '-U', 'postgres', '-d', 'jobwatch', '-L', '/tmp/toc', '/b.dump')
    with connect(config(work, 'postgres')) as conn:
        got = table_digests(conn, PUBLIC)
        want = {t: m['fingerprint']['tables'][t] for t in PUBLIC}
        print('restored rows match the backup manifest:', {t: (got[t]['count'], got[t] == want[t]) for t in PUBLIC})
        if got != want:
            raise SystemExit('Restored rows differ from the manifest')
    started = time.monotonic()
    with connect(config(work, 'jobwatch_migrator')) as conn:
        print('applied', migrate(conn), f'in {time.monotonic() - started:.1f}s')
    with connect(config(work, 'postgres')) as conn:
        after = table_digests(conn, PUBLIC[1:])
        print('unchanged by migrations:', {t: after[t] == got[t] for t in PUBLIC[1:]})
        conn.execute('VACUUM ANALYZE')
        conn.execute('SELECT pg_stat_reset()')
        (work / 'baseline.json').write_text(json.dumps({'tables': after, 'storage': storage(conn)}))


def storage(conn):
    conn.execute('CHECKPOINT')
    rel = {r['t']: r['b'] for r in conn.execute("""SELECT c.relname t,pg_total_relation_size(c.oid) b FROM pg_class c
        JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='jobwatch' AND c.relkind='r'""")}
    return {'database': conn.execute('SELECT pg_database_size(current_database()) n').fetchone()['n'], 'relations': rel,
            'wal_lsn': conn.execute("SELECT pg_wal_lsn_diff(pg_current_wal_lsn(),'0/0')::bigint n").fetchone()['n']}


def freeze(work):
    with connect(config(work, 'jobwatch_owner')) as conn:
        rows = conn.execute("""SELECT v.id::text id,v.evidence_sha256 sha,p.provider,v.origin,p.board,v.posting_key,octet_length(v.evidence) size,
            coalesce(v.description_text,'')='' AS empty,v.nul_replaced nul,EXISTS(SELECT 1 FROM jobwatch.listing_observations o
            WHERE o.seen_version=v.id) AS captured FROM jobwatch.posting_versions v JOIN jobwatch.postings p USING(posting_key)""").fetchall()
    if any(r['captured'] for r in rows):
        raise SystemExit('Capture-backed versions need an explicit qualified_capture route')
    order = sorted(rows, key=lambda r: md5((r['id'] + 'm5-rehearsal').encode()).hexdigest())
    chosen = {}
    # Edge cases first: size extremes, no text, replaced NULs and whole histories of the most-revised listings.
    by_size = sorted(order, key=lambda r: r['size'])
    history = Counter(r['posting_key'] for r in order)
    revised = {k for k, _ in sorted(history.items(), key=lambda x: (-x[1], x[0]))[:4]}
    for group, n in ((by_size[-6:], 6), (by_size[:4], 4), ([r for r in order if r['empty']], 4), ([r for r in order if r['nul']], 2),
                     ([r for k in sorted(revised) for r in [x for x in order if x['posting_key'] == k][:3]], 12)):
        chosen |= {r['id']: r for r in group[:n]}
    # Then every provider/origin cell in turn, spreading over the boards inside a cell.
    cells = defaultdict(list)
    seen = Counter()
    for r in order:
        seen[r['provider'], r['origin'], r['board']] += 1
        cells[r['provider'], r['origin']].append((seen[r['provider'], r['origin'], r['board']], len(cells[r['provider'], r['origin']]), r))
    queues = [[r for *_, r in sorted(cells[c], key=lambda x: x[:2])] for c in sorted(cells)]
    while len(chosen) < 100:
        for q in queues:
            while q and q[0]['id'] in chosen:
                q.pop(0)
            if q and len(chosen) < 100:
                chosen[q[0]['id']] = q[0]
    stages = {'100': list(chosen.values())}
    stages['1000'] = stages['100'] + [r for r in order if r['id'] not in chosen][:900]
    ids = {r['id'] for r in stages['1000']}
    stages['all'] = stages['1000'] + [r for r in order if r['id'] not in ids]
    for name, part in stages.items():
        entries = [{'version_id': r['id'], 'evidence_sha256': r['sha'], 'route': 'retained_only'} for r in part]
        path = work / f'manifest-{name}.json'
        path.write_text(json.dumps(entries))
        print(name, len(part), 'boards', len({(r['provider'], r['board']) for r in part}), 'listings', len({r['posting_key'] for r in part}),
              'no text', sum(r['empty'] for r in part), 'sha256', sha256(path.read_bytes()).hexdigest(),
              dict(sorted(Counter(r['provider'] + '/' + r['origin'] for r in part).items())))


def batch(args):
    work, entries, grades = args
    import logging
    logging.disable(logging.CRITICAL)   # Hamilton tracebacks can quote advert text
    from jobwatch.analysis.postgres import replay_retained_versions
    from jobwatch.postgres.publisher import Collector
    collector = Collector(config(work, 'jobwatch_collector'), actor='collector:m5-rehearsal')
    out = []
    for e in entries:   # one version per call gives a latency for each version
        started = time.monotonic()
        r = replay_retained_versions(collector, [e], grade_codes=grades)['versions'][0]
        out.append({**r, 'seconds': time.monotonic() - started})
    return out, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024


ARTIFACTS = """SELECT a.artifact_id,a.output,e.executed_at::text FROM jobwatch.analysis_artifacts a
    JOIN jobwatch.transformation_executions e ON e.execution_id=a.execution"""
CLAIMS = 'SELECT assertion_id,recorded_at::text,record_order FROM jobwatch.assertions'


def counts(conn):
    names = ('analysis_artifacts', 'transformation_executions', 'payloads', 'document_versions', 'assertions', 'qualification_claims',
             'timing_claims', 'evidence_locators', 'analysis_failures', 'execution_input_captures', 'captured_representations',
             'listing_observations', 'fetch_attempts')
    return {n: conn.execute('SELECT count(*) n FROM jobwatch.' + n).fetchone()['n'] for n in names}


def run(work, stage, label, workers, grades):
    entries = json.loads((work / f'manifest-{stage}.json').read_text())
    base = json.loads((work / 'baseline.json').read_text())
    with connect(config(work, 'postgres')) as conn:
        prior = {q: {tuple(r.values()) for r in conn.execute(q)} for q in (ARTIFACTS, CLAIMS)}
        before, disk = counts(conn), storage(conn)
    size = max(1, min(25, len(entries) // workers))
    parts = [(work, entries[i:i + size], grades) for i in range(0, len(entries), size)]
    started = time.monotonic()
    with ProcessPoolExecutor(workers) as pool:
        done = list(pool.map(batch, parts))
    wall = time.monotonic() - started
    rows = [r for part, _ in done for r in part]
    (work / f'receipt-{label}.json').write_text(json.dumps(rows))
    seconds = sorted(r['seconds'] for r in rows)
    with connect(config(work, 'postgres')) as conn:
        after, disk2 = counts(conn), storage(conn)
        kept = all(prior[q] <= {tuple(r.values()) for r in conn.execute(q)} for q in prior)
        changed = conn.execute("""SELECT relname,n_tup_upd,n_tup_del FROM pg_stat_user_tables
            WHERE schemaname='jobwatch' AND n_tup_upd+n_tup_del>0""").fetchall()
        source = table_digests(conn, PUBLIC[1:]) == base['tables']
        per = conn.execute("""SELECT t.definition_key node,count(*) n,sum(p.byte_length)::bigint bytes FROM jobwatch.analysis_artifacts a
            JOIN jobwatch.transformation_executions e ON e.execution_id=a.execution JOIN jobwatch.transformations t ON t.transformation_id=e.operation
            JOIN jobwatch.payloads p ON p.sha256=a.output GROUP BY 1 ORDER BY 1""").fetchall()
    report = {
        'stage': stage, 'label': label, 'versions': len(rows), 'workers': workers, 'wall_seconds': round(wall, 1),
        'versions_per_second': round(len(rows) / wall, 2),
        'latency': {'median': round(statistics.median(seconds), 3), 'p95': round(seconds[int(.95 * (len(seconds) - 1))], 3), 'max': round(seconds[-1], 3)},
        'worker_peak_mb': max(m for _, m in done), 'outcomes': dict(Counter(r['outcome'] for r in rows)),
        'source_failures': dict(Counter(r['reason'] for r in rows if 'reason' in r)),
        'branch_failures': dict(Counter(k for r in rows for k in r.get('failures', {}))),
        'events': {f'{n}:{o}': c for (n, o), c in sorted(Counter((e['node'], e['outcome']) for r in rows for e in r.get('executions', [])).items())},
        'rows_added': {k: after[k] - before[k] for k in after if after[k] != before[k]}, 'rows_total': after,
        'database_bytes_added': disk2['database'] - disk['database'], 'wal_bytes': disk2['wal_lsn'] - disk['wal_lsn'], 'database_bytes': disk2['database'],
        'relation_bytes_added': {k: v - disk['relations'][k] for k, v in sorted(disk2['relations'].items(), key=lambda x: disk['relations'][x[0]] - x[1])
                                 if v != disk['relations'][k]},
        'artifact_json_bytes': {r['node']: [r['n'], r['bytes']] for r in per},
        'preserved': {'source_tables_identical_to_restore': source, 'earlier_artifacts_and_claims_identical': kept,
                      'updated_or_deleted_rows': {r['relname']: [r['n_tup_upd'], r['n_tup_del']] for r in changed}}}
    (work / f'report-{label}.json').write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


def queries(work):
    text = (ROOT / 'docs/ontology/m5/research_queries.sql').read_text()
    statements = [s for s in text.split(';\n') if 'SELECT' in s]
    with connect(config(work, 'jobwatch_owner')) as conn:
        pick = lambda q: (conn.execute(q).fetchone() or {}).get('x')
        values = {'posting_key': pick('SELECT posting_key x FROM jobwatch.posting_versions GROUP BY 1 ORDER BY count(*) DESC,1 LIMIT 1'),
                  'assertion_id': pick('SELECT assertion_id x FROM jobwatch.assertions ORDER BY 1 LIMIT 1'),
                  'artifact_id': pick("SELECT artifact_id x FROM jobwatch.research_listing_analysis ORDER BY 1 LIMIT 1"),
                  'evidence_cutoff': '2027-01-01', 'interpretation_cutoff': '2027-01-01'}
        for s in statements + ['SELECT * FROM jobwatch.research_listing_claims', 'SELECT * FROM jobwatch.research_claim_support',
                               'SELECT * FROM jobwatch.research_analysis_failures']:
            started = time.monotonic()
            n = len(conn.execute(s, values).fetchall())
            line = next(x for x in s.splitlines() if 'FROM jobwatch' in x)
            print(f'{time.monotonic() - started:8.3f}s {n:7d} rows ', line.strip())


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--work', type=Path, required=True)
    sub = p.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('restore')
    r.add_argument('dump', type=Path)
    r.add_argument('manifest', type=Path)
    sub.add_parser('freeze')
    r = sub.add_parser('run')
    r.add_argument('stage', choices=('100', '1000', 'all'))
    r.add_argument('--label')
    r.add_argument('--workers', type=int, default=1)
    r.add_argument('--grades', type=json.loads)
    sub.add_parser('queries')
    a = p.parse_args()
    if a.cmd == 'restore':
        restore(a.work, a.dump, a.manifest)
    elif a.cmd == 'freeze':
        freeze(a.work)
    elif a.cmd == 'run':
        run(a.work, a.stage, a.label or a.stage, a.workers, a.grades)
    else:
        queries(a.work)


if __name__ == '__main__':
    main()
