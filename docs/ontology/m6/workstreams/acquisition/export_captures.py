"""Export retained discovery captures from a disposable, network-less restore into one private file. Read-only.

  export_captures.py CONTAINER DATABASE EMPLOYERS.json [EMPLOYERS.json ...] --out PRIVATE.pickle [--void void.json]

Each employer keeps its stored plan and every response of its latest valid run, exactly as recorded: status, safe headers,
completeness, failure reason, received bytes and body. The output holds public pages and employer names: never commit it.
"""
import argparse
import base64
from collections import Counter
import json
from pathlib import Path
import pickle
import subprocess

SQL = """SELECT row_to_json(t) FROM (
 SELECT e.slug, r.acquisition_run_id run, r.termination_reason ended, p.scope_definition plan, f.requested_uri u, f.purpose, f.status_code s,
        f.response_metadata m, f.failure_reason r, f.bytes_received n, c.completeness c, encode(b.stored_bytes,'base64') b, f.reserved_at at
 FROM jobwatch.acquisition_runs r JOIN jobwatch.acquisition_plans p ON p.acquisition_plan_id=r.plan JOIN jobwatch.employers e ON e.id=p.employer
 JOIN jobwatch.fetch_attempts f ON f.run=r.acquisition_run_id
 LEFT JOIN jobwatch.captured_representations c ON c.origin_attempt=f.fetch_attempt_id LEFT JOIN jobwatch.payloads b ON b.sha256=c.payload
 WHERE e.slug LIKE 'pilot-%' ORDER BY r.registered_at, f.reserved_at) t"""


def rows(container, database):
    proc = subprocess.Popen(['docker', 'exec', container, 'psql', '-X', '-U', 'postgres', '-d', database, '-At', '-c', SQL], stdout=subprocess.PIPE, text=True)
    for line in proc.stdout:
        yield json.loads(line)
    if proc.wait():
        raise SystemExit('export query failed')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('container')
    p.add_argument('database')
    p.add_argument('employers', type=Path, nargs='+')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--void', type=Path)
    a = p.parse_args()
    people = {'pilot-' + e['id'].lower(): e for f in a.employers for e in json.loads(f.read_text())}
    void = set(json.loads(a.void.read_text())) if a.void else set()
    runs = {}
    for r in rows(a.container, a.database):
        if r['slug'] not in people or r['run'] in void:
            continue
        run = runs.setdefault(r['slug'], {}).setdefault(r['run'], {'plan': json.loads(r['plan']), 'ended': r['ended'], 'pages': {}, 'order': []})
        meta = json.loads(r['m']) if isinstance(r['m'], str) else r['m'] or {'headers': [], 'omitted_names': []}
        body = base64.b64decode(r['b']) if r['b'] is not None else None
        run['pages'][r['u']] = (r['s'], meta, body, r['c'] == 'complete', r['r'], r['n'] if r['n'] is not None else len(body or b''))
        run['order'].append((r['u'], r['purpose']))
    out, seen = [], Counter()
    for slug, found in sorted(runs.items()):
        e = people[slug]
        # A preflight run reads four pages; the crawl proper is the last run with the largest budget.
        run = max(enumerate(found.values()), key=lambda x: (x[1]['plan']['request_limit'], x[0]))[1]
        out.append({'id': e['id'], 'name': e['name'], 'stratum': e.get('stratum', 'pilot-' + e['id'][0]), 'known': [k.lower() for k in e.get('known_boards', [])], **run})
        seen[out[-1]['stratum']] += 1
    a.out.write_bytes(pickle.dumps(out))
    a.out.chmod(0o600)
    print(a.database, dict(seen), 'pages', sum(len(e['pages']) for e in out), 'without employer runs', len(people) - len(out))


if __name__ == '__main__':
    main()
