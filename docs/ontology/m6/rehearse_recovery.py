"""Production backup code on a populated ontology database, restored into a separate container. Disposable only.

  rehearse_recovery.py --work DIR     after `rehearsal.py --work DIR restore ...` and any loading steps

The unmodified backup/restore functions run in memory-limited, network-less containers of the qualified image, with the
real pg_dump and pg_restore. The source is reached through its private Unix socket. Prints counts, sizes and timings only.
"""
import argparse
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
IMAGE, SOURCE, TARGET = 'jobwatch-postgres-vector:17.11-0.8.7', 'jobwatch-m6-rehearsal', 'jobwatch-m6-recovery'
MEMORY = '1024m'


def inside(step):
    """Runs in the container: DIR/out is /out, the database socket is /sock."""
    sys.path[:0] = ['/repo/src', '/repo/infra/aws/scripts', '/libs']
    import database_backup as b
    from jobwatch.postgres.connection import DatabaseConfig, connect
    os.environ.update(PGHOST='/sock', PGUSER='jobwatch_migrator', PGDATABASE='jobwatch')
    config = lambda user: DatabaseConfig(f'host=/sock dbname=jobwatch user={user}', purpose='migration', statement_timeout_ms=1_200_000,
                                         idle_transaction_timeout_ms=1_200_000)
    archive, out, started = Path('/out/recovery.dump'), {'step': step}, time.monotonic()
    if step == 'backup':
        with connect(config('jobwatch_migrator')) as conn:
            b.fingerprint(conn)
            out['fingerprint_seconds'] = round(time.monotonic() - started, 1)
            m = b.backup(conn, archive)
        tables = m['fingerprint']['tables']
        out.update(archive_mb=round(m['archive_bytes'] / 1e6, 1), mode=m['fingerprint_mode'], tables=len(tables),
                   rows=sum(t['count'] for t in tables.values()), payload_rows=tables['payloads']['count'],
                   registrations=tables['employer_registrations']['count'], captures=tables['captured_representations']['count'])
    else:
        m = json.loads(archive.with_suffix('.json').read_text())
        with connect(config('postgres')) as conn:
            b.prepare_recovery_roles(conn, m)
        with connect(config('jobwatch_migrator')) as conn:
            out.update(b.restore(conn, archive, m))
            out['restore_and_verify_seconds'] = round(time.monotonic() - started, 1)
            try:
                b.restore(conn, archive, m)
            except b.BackupError as exc:
                out['second_restore_refused'] = str(exc)
            # Controls: the check must notice one changed byte and one changed exact number, then agree again.
            good = m['fingerprint']['tables']
            for table, change in (('payloads', "stored_bytes=set_byte(stored_bytes,0,(get_byte(stored_bytes,0)+1)%256) WHERE sha256=(SELECT min(sha256) FROM jobwatch.payloads WHERE byte_length>0)"),
                                  ('acquisition_plans', "decision_budget_usd=decision_budget_usd+0.000001 WHERE acquisition_plan_id=(SELECT min(acquisition_plan_id) FROM jobwatch.acquisition_plans WHERE decision_budget_usd IS NOT NULL)")):
                try:
                    with conn.transaction():
                        n = conn.execute(f'UPDATE jobwatch.{table} SET ' + change).rowcount
                        now = b.fingerprint(conn)['tables']
                        out[f'change in {table} detected'] = n == 1 and [t for t in good if now[t] != good[t]] == [table]
                        raise InterruptedError
                except InterruptedError:
                    pass
                except Exception as exc:
                    out[f'change in {table} detected'] = f'refused by the database: {type(exc).__name__}'
            out['unchanged_afterwards'] = b.fingerprint(conn) == m['fingerprint']
    out['seconds'] = round(time.monotonic() - started, 1)
    out['python_peak_mb'] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    out['utilities_peak_mb'] = round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024)
    print(json.dumps(out))


def docker(*args, **kw):
    return subprocess.run(['docker', *map(str, args)], check=True, text=True, **kw)


def step(name, work, socket):
    import psycopg
    import typing_extensions
    libs = work / 'libs'
    libs.mkdir(exist_ok=True)
    mounts = []
    for m in (psycopg, typing_extensions):   # pure-Python client; the image supplies libpq 17
        path = Path(m.__file__).parent if m is psycopg else Path(m.__file__)
        mounts += ['-v', f'{path}:/libs/{path.name}:ro']
    docker('run', '--rm', '--pull', 'never', '--network', 'none', '--memory', MEMORY, '--memory-swap', MEMORY, '--user', f'{os.getuid()}:{os.getgid()}',
           '-e', 'PYTHONDONTWRITEBYTECODE=1', '-v', f'{ROOT}:/repo:ro', *mounts, '-v', f'{work / "recovery"}:/out', '-v', f'{socket}:/sock',
           '--entrypoint', 'python3', IMAGE, '/repo/docs/ontology/m6/rehearse_recovery.py', '--inside', name)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--work', type=Path)
    p.add_argument('--inside', choices=('backup', 'restore'), help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.inside:
        return inside(a.inside)
    work = a.work.resolve()
    (work / 'recovery').mkdir(mode=0o700)   # refuses to reuse an earlier result
    sql = lambda box, db, text: docker('exec', '-i', box, 'psql', '-Xqv', 'ON_ERROR_STOP=1', '-U', 'postgres', '-d', db, input=text)
    sql(SOURCE, 'postgres', 'GRANT CONNECT,CREATE ON DATABASE jobwatch TO jobwatch_migrator;')
    step('backup', work, work / 'sock')
    socket = work / 'recovery-sock'
    socket.mkdir()
    socket.chmod(0o777)   # the parent directory stays private
    docker('run', '-d', '--pull', 'never', '--name', TARGET, '--label', 'jobwatch.m6-rehearsal=1', '--network', 'none', '--shm-size', '256m',
           '-e', 'POSTGRES_HOST_AUTH_METHOD=trust', '-v', f'{socket}:/var/run/postgresql', IMAGE, stdout=subprocess.DEVNULL)
    try:
        for _ in range(120):
            if subprocess.run(['docker', 'exec', TARGET, 'pg_isready', '-q', '-h', '127.0.0.1', '-U', 'postgres']).returncode == 0:
                break
            time.sleep(.5)
        sql(TARGET, 'postgres', 'CREATE DATABASE jobwatch;')
        sql(TARGET, 'jobwatch', "CREATE EXTENSION vector WITH SCHEMA public VERSION '0.8.7';")
        step('restore', work, socket)
    finally:
        docker('rm', '-fv', TARGET, stdout=subprocess.DEVNULL)


if __name__ == '__main__':
    main()
