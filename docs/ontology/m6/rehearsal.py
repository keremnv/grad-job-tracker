"""Bounded real-dataset registration rehearsal on a disposable restore. Never a production target, no network.

  restore  BACKUP.dump MANIFEST.json   network-less container with PUBLIC posting tables (M5 procedure), then migrations
  run      SNAPSHOTS.json              interrupt, resume, race, replay, reconcile and review local snapshots

SNAPSHOTS.json: [{"kind", "path", "source_uri", "observed_at", "limit"}]. Everything is written below --work
(private, outside Git). Only counts, sizes and timings are printed, never names or rows.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('m5_rehearsal', ROOT / 'docs/ontology/m5/rehearsal.py')
m5 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m5)
m5.NAME, m5.LABEL = 'jobwatch-m6-rehearsal', 'jobwatch.m6-rehearsal=1'

from jobwatch.discovery.employer_seeds import dataset_candidates  # noqa: E402
from jobwatch.postgres.connection import connect  # noqa: E402
from jobwatch.postgres.employer_registration import (  # noqa: E402
    candidate_matches, create_reviewed_employer, import_batch, latest_review, publish_identifier_claim,
    registrations_needing_review, review_registration)

ACTOR = 'operator:m6-rehearsal'
WRITTEN = ('resources', 'payloads', 'transformations', 'transformation_executions', 'document_versions',
           'evidence_locators', 'employer_registrations')
# Written out again here on purpose, so the reconciliation does not reuse the adapter's own lists.
KEPT = {'gender_pay_gap': {'EmployerName', 'CurrentName', 'EmployerId', 'CompanyNumber', 'SicCodes', 'EmployerSize', 'PostCode',
                           'CompanyLinkToGPGInfo'},
        'ats_companies': {'name', 'ats', 'slug', 'url'},
        'stapply_postings': {'company', 'company_website', 'country_iso', 'location', 'title', 'ats_type', 'url', 'is_stale'},
        'govuk_orgs': {'title', 'web_url', 'format', 'details.slug', 'details.govuk_status', 'details.content_id'}}


def worker(work, snap, batch):
    """Import one snapshot in batches, saving the cursor only after each batch; restarts from the saved cursor."""
    receipt = work / f'cursor-{snap["kind"]}.json'
    state = json.loads(receipt.read_text()) if receipt.exists() else {'after': 0, 'sha': None, 'inserted': 0, 'reused': 0, 'processed': 0}
    with connect(m5.config(work, 'jobwatch_collector')) as conn:
        while state['after'] < snap['limit']:
            items = dataset_candidates(snap['path'], snap['kind'], source_uri=snap['source_uri'], limit=batch,
                                       observed_at=datetime.fromisoformat(snap['observed_at']),
                                       start_after=state['after'], expected_sha256=state['sha'])
            items = [c for c in items if int(c.row_locator.split(':')[1]) <= snap['limit']]
            if not items:
                break
            r = import_batch(conn, items, actor=ACTOR)
            state = {'after': int(items[-1].row_locator.split(':')[1]), 'sha': items[0].snapshot_sha256,
                     **{k: state[k] + r[k] for k in ('inserted', 'reused', 'processed')}}
            receipt.write_text(json.dumps(state))
    return state


def spawn(work, snap, batch=500):
    return subprocess.Popen([sys.executable, __file__, '--work', str(work), 'worker', json.dumps(snap), str(batch)],
                            stdout=subprocess.PIPE, text=True)


def finish(p):
    out, _ = p.communicate()
    if p.returncode:
        raise SystemExit(f'worker failed: {p.returncode}')
    return json.loads(out)


def counts(conn):
    names = [r['t'] for r in conn.execute("SELECT tablename t FROM pg_tables WHERE schemaname='jobwatch' ORDER BY 1")]
    return {t: conn.execute('SELECT count(*) n FROM jobwatch.' + t).fetchone()['n'] for t in names}


def content(conn):
    """Digest of every row the import wrote, so an identical replay can be proved to change nothing."""
    return {t: conn.execute(f"SELECT count(*) n,md5(string_agg(h,'' ORDER BY h)) h FROM (SELECT md5(x::text) h FROM jobwatch.{t} x) y").fetchone()
            for t in WRITTEN}


def source_rows(snap):
    if snap['kind'] == 'govuk_orgs':
        data = json.loads(Path(snap['path']).read_text(encoding='utf-8'))
        rows = [{**{k: v for k, v in r.items() if isinstance(v, str)},
                 **{'details.' + k: v for k, v in r['details'].items() if isinstance(v, str)}} for r in data]
    else:
        with open(snap['path'], encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
    return rows[:snap['limit']]


def expected(kind, row):
    """Independent statement of what a source row should become: (name, namespace, identifier) or None."""
    if kind == 'gender_pay_gap':
        n = row['CompanyNumber'].strip()
        return (row['CurrentName'].strip() or row['EmployerName'].strip(), *(('uk.companies_house', n) if len(n) == 8 else (None, None)))
    if kind == 'govuk_orgs':
        return row['title'].strip(), 'gov.uk.organisation_content', row['details.content_id']
    if kind == 'stapply_postings':
        return (row['company'].strip(), None, None) if row['country_iso'] == 'GB' and row['is_stale'] == 'false' and row['company'].strip() else None
    return (row['name'].strip(), None, None) if row['name'].strip() else None


def reconcile(conn, snaps):
    out = {}
    for s in snaps:
        kind, rows, bad = s['kind'], source_rows(s), Counter()
        want = {i: e for i, r in enumerate(rows, 1) if (e := expected(kind, r))}
        file_sha = sha256(Path(s['path']).read_bytes()).hexdigest()
        got = conn.execute("""SELECT r.*,p.stored_bytes,p.sha256 AS payload_sha,d.origin_capture,s.uri,n.exact_quote AS name_quote,
              n.field_path AS name_path,i.exact_quote AS id_quote,i.field_path AS id_path,w.exact_quote AS web_quote,t.definition_key
            FROM jobwatch.employer_registrations r JOIN jobwatch.resources s ON s.resource_id=r.resource
            JOIN jobwatch.document_versions d ON d.document_version_id=r.projection JOIN jobwatch.payloads p ON p.sha256=d.payload
            JOIN jobwatch.transformation_executions e ON e.execution_id=r.produced_by
            JOIN jobwatch.transformations t ON t.transformation_id=e.operation
            JOIN jobwatch.evidence_locators n ON n.evidence_locator_id=r.name_locator
            LEFT JOIN jobwatch.evidence_locators i ON i.evidence_locator_id=r.identifier_locator
            LEFT JOIN jobwatch.evidence_locators w ON w.evidence_locator_id=r.website_locator
            WHERE r.source_kind=%s AND r.snapshot_sha256=%s""", (kind, file_sha)).fetchall()
        seen = Counter(int(r['row_locator'].split(':')[1]) for r in got)
        for r in got:
            i = int(r['row_locator'].split(':')[1])
            raw, body = rows[i - 1], json.loads(bytes(r['stored_bytes']))
            name, ns, value = want.get(i, (None, None, None))
            for label, ok in (
                    ('row not expected', i in want), ('name', r['name'] == name),
                    ('identifier', (r['identifier_namespace'], r['identifier_value']) == (ns, value)),
                    ('payload digest', sha256(bytes(r['stored_bytes'])).hexdigest() == r['payload_sha']),
                    ('payload equals source fields', body == {k: raw[k] for k in KEPT[kind] if k in raw}),
                    ('name quote', body[r['name_path'][1:]] == r['name_quote'] and r['name_quote'].strip() == name),
                    ('identifier quote', value is None or body[r['id_path'][1:]] == r['id_quote'] == value),
                    ('website quote', r['website_hint'] is None or r['web_quote'] == raw['company_website']),
                    ('source and time', r['uri'] == s['source_uri'] and r['observed_at'] == datetime.fromisoformat(s['observed_at'])),
                    ('no invented capture', r['origin_capture'] is None and r['definition_key'] == 'employer_registration_projection'),
                    ('actor', r['submitted_by'] == ACTOR and r['submitted_login'] == 'jobwatch_collector')):
                bad[label] += not ok
        out[kind] = {'source_rows': len(rows), 'expected': len(want), 'registered': len(got), 'missing': len(want.keys() - seen.keys()),
                     'duplicated': sum(n > 1 for n in seen.values()), 'mismatches': {k: v for k, v in bad.items() if v},
                     'fields_checked': len(bad), 'with_identifier': sum(r['identifier_value'] is not None for r in got),
                     'with_website': sum(r['website_hint'] is not None for r in got),
                     'with_posting_or_board_url': sum(bool(r['posting_url'] or r['board_url']) for r in got),
                     'early_career_titles': sum(r['early_career_title'] for r in got), 'distinct_name_keys': len({r['name_key'] for r in got})}
    return out


def refused(fn):
    try:
        fn()
    except ValueError as e:
        return str(e)
    raise SystemExit('expected a refusal')


def reviews(work):
    """Fixture reviews on the disposable copy only. They exercise the path and are not identity decisions."""
    out = {}
    with connect(m5.config(work, 'jobwatch_owner')) as own, connect(m5.config(work, 'jobwatch_collector')) as col:
        rows = own.execute("""SELECT registration_id,source_kind,identifier_value FROM jobwatch.employer_registrations ORDER BY registration_id""").fetchall()
        sample = rows[::max(1, len(rows) // 400)]
        started = time.monotonic()
        found = [(r, candidate_matches(own, r['registration_id'])) for r in sample]
        out['blocker_ms_per_registration'] = round(1000 * (time.monotonic() - started) / len(sample), 1)
        names = own.execute("""SELECT DISTINCT ON (r.registration_id) r.registration_id,r.source_kind,r.identifier_value,e.id AS employer
            FROM jobwatch.employer_registrations r JOIN jobwatch.employers e ON lower(e.name)=r.name_key
            ORDER BY r.registration_id""").fetchall()
        out['exact_name_matches'] = dict(Counter(r['source_kind'] for r in names))
        reasons = Counter()
        for r in names:
            for m in candidate_matches(own, r['registration_id']):
                reasons['+'.join(m['reasons'])] += 1
        out['sample_with_match'] = sum(bool(m) for _, m in found)
        out['match_reasons'] = dict(reasons)
        linked = [r for r in names if r['identifier_value']][:10]
        claims = []
        for r in linked:
            rid = r['registration_id']
            v = review_registration(own, rid, employer_id=r['employer'], status='accepted', reason='Rehearsal fixture',
                                    actor=ACTOR, expected_review_id=None)
            a = publish_identifier_claim(col, rid, actor=ACTOR)
            assert a and a == publish_identifier_claim(col, rid, actor=ACTOR)
            claims.append((rid, v, a))
        out['linked_with_claim'] = len(claims)
        if claims:
            rid, v, a = claims[0]
            out['stale_review'] = refused(lambda: review_registration(own, rid, status='disputed', reason='x', actor=ACTOR, expected_review_id=None))
            review_registration(own, rid, status='disputed', reason='Rehearsal correction', actor=ACTOR, expected_review_id=v)
            assert publish_identifier_claim(col, rid, actor=ACTOR) is None and latest_review(own, rid)['status'] == 'disputed'
            out['claim_kept_after_dispute'] = own.execute('SELECT count(*) n FROM jobwatch.employer_identifier_claims WHERE assertion=%s', (a,)).fetchone()['n']
        fresh = next(r for r, m in found if not m and r['source_kind'] == 'gender_pay_gap' and r['identifier_value'])
        eid, _ = create_reviewed_employer(own, fresh['registration_id'], slug='m6-rehearsal-employer', name='M6 rehearsal employer',
                                          reason='Rehearsal fixture', actor=ACTOR, expected_review_id=None)
        assert publish_identifier_claim(col, fresh['registration_id'], actor=ACTOR)
        out['created_employer'] = own.execute('SELECT careers_url,watch_status FROM jobwatch.employers WHERE id=%s', (eid,)).fetchone()
        started = time.monotonic()
        out['queue_page'] = len(registrations_needing_review(own, limit=500))
        out['queue_ms'] = round(1000 * (time.monotonic() - started), 1)
    return out


def run(work, path):
    snaps = json.loads(path.read_text())
    for s in snaps:
        s['limit'] = min(s['limit'], len(source_rows({**s, 'limit': 10**9})))
    report = {}
    with connect(m5.config(work, 'postgres')) as conn:
        public = m5.table_digests(conn, m5.PUBLIC[1:])
        before, disk = counts(conn), m5.storage(conn)
        if before['employer_registrations']:
            raise SystemExit('Start from a fresh restore')
        # 1. Kill one import inside a batch, before its cursor is saved, then restart every dataset from its cursor.
        started = time.monotonic()
        p = spawn(work, snaps[0])
        while conn.execute('SELECT count(*) n FROM jobwatch.employer_registrations').fetchone()['n'] < 620 and p.poll() is None:
            time.sleep(.005)
        p.send_signal(signal.SIGKILL)
        p.communicate()
        cut = counts(conn)
        cursor = json.loads((work / f'cursor-{snaps[0]["kind"]}.json').read_text())
        report['interruption'] = {
            'exit': p.returncode, 'committed': cut['employer_registrations'], 'cursor': cursor['after'],
            'incomplete_registrations': conn.execute("""SELECT (SELECT count(*) FROM jobwatch.document_versions WHERE
                representation='employer_registration_projection') + (SELECT count(*) FROM jobwatch.transformation_executions)
                - 2*(SELECT count(*) FROM jobwatch.employer_registrations) AS n""").fetchone()['n']}
        # The second dataset is imported by two racing workers with separate cursors.
        rival = work / 'rival'
        rival.mkdir()
        (rival / 'sock').symlink_to((work / 'sock').resolve())
        with ThreadPoolExecutor() as pool:
            done = list(pool.map(finish, [*(spawn(work, s) for s in snaps), spawn(rival, snaps[1])]))
        report['import_seconds'] = round(time.monotonic() - started, 1)
        report['resumed'] = done[0]
        report['race'] = [done[1], done[-1]]
        report['imports'] = {s['kind']: d for s, d in zip(snaps, done)}
        after, disk2, first = counts(conn), m5.storage(conn), content(conn)
        report['rows_added'] = {t: after[t] - before[t] for t in after if after[t] != before[t]}
        report['storage'] = {'database_bytes_added': disk2['database'] - disk['database'], 'wal_bytes': disk2['wal_lsn'] - disk['wal_lsn'],
                             'bytes_per_registration': round((disk2['database'] - disk['database']) / after['employer_registrations'])}
        report['reconciliation'] = reconcile(conn, snaps)
        # 2. Identical replay from the beginning.
        for f in work.glob('cursor-*.json'):
            f.unlink()
        started = time.monotonic()
        with ThreadPoolExecutor() as pool:
            again = list(pool.map(finish, [spawn(work, s) for s in snaps]))
        report['replay'] = {'inserted': sum(d['inserted'] for d in again), 'reused': sum(d['reused'] for d in again),
                            'seconds': round(time.monotonic() - started, 1), 'all_rows_identical': content(conn) == first and counts(conn) == after}
        # 3. Changed input is refused on resume; a refreshed file registers unchanged rows again.
        s = snaps[0]
        copy = work / 'refreshed.csv'
        copy.write_bytes(Path(s['path']).read_bytes() + b'\n')
        kw = dict(source_uri=s['source_uri'], observed_at=datetime.fromisoformat(s['observed_at']), limit=100)
        old = dataset_candidates(s['path'], s['kind'], **kw)
        report['changed_file'] = refused(lambda: dataset_candidates(copy, s['kind'], **kw, start_after=100, expected_sha256=old[0].snapshot_sha256))
        new = dataset_candidates(copy, s['kind'], **kw)
        with connect(m5.config(work, 'jobwatch_collector')) as c:
            report['refresh_of_100_unchanged_rows'] = import_batch(c, new, actor=ACTOR)
        # 4. Reviews, then preservation, backup and agent-schema checks.
        report['reviews'] = reviews(work)
        final = m5.table_digests(conn, m5.PUBLIC[1:])
        report['public_tables_unchanged'] = {t: final[t] == public[t] for t in public if t != 'employers'}
        report['employers_added'] = final['employers']['count'] - public['employers']['count']
        report['activation_rows'] = {t: counts(conn)[t] for t in ('discovered_boards', 'discovery_outcomes', 'captured_representations', 'fetch_attempts')}
        report['updated_or_deleted'] = {r['relname']: [r['n_tup_upd'], r['n_tup_del']] for r in conn.execute("""SELECT relname,n_tup_upd,n_tup_del
            FROM pg_stat_user_tables WHERE schemaname='jobwatch' AND n_tup_upd+n_tup_del>0""")}
        from database_backup import fingerprint
        try:
            report['backup_fingerprint'] = sorted(fingerprint(conn)['tables'])
        except Exception as e:
            report['backup_fingerprint'] = f'{type(e).__name__}: {e}'
    (work / 'report.json').write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps(report, indent=1, default=str))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--work', type=Path, required=True)
    sub = p.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('restore')
    r.add_argument('dump', type=Path)
    r.add_argument('manifest', type=Path)
    sub.add_parser('run').add_argument('snapshots', type=Path)
    r = sub.add_parser('worker', help=argparse.SUPPRESS)
    r.add_argument('snapshot', type=json.loads)
    r.add_argument('batch', type=int)
    a = p.parse_args()
    if a.cmd == 'restore':
        m5.restore(a.work, a.dump, a.manifest)
    elif a.cmd == 'run':
        run(a.work, a.snapshots)
    else:
        print(json.dumps(worker(a.work, a.snapshot, a.batch)))


if __name__ == '__main__':
    main()
