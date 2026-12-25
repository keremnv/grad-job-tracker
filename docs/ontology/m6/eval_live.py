"""Independent live evaluation of the unified discovery run. Needs the owner's approval; the protocol is in INDEPENDENT_EVALUATION.md.

  draw REGISTER.json TECHLIST.json   choose the employers from the private outputs of eval_independent.py (offline)
  start                              empty disposable database in a container without network
  run APPROVAL.json                  live: one unified run per employer, all sharing one pacer and one request budget
  report                             counts by stratum; names and evidence for hand judgement go to --work only

--work DIR stays outside Git. APPROVAL.json is written only after the owner approves:
{"approved_by", "approved_on", "employers_sha256", "requests", "model_usd": 0}
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import random
import re
import statistics
import subprocess
import time

from pilot_m6c import Budget, connect, employer_row, m5
from jobwatch.discovery.employer_seeds import site
from jobwatch.discovery.focused_http import HostPacer, PublicTransport
from jobwatch.postgres.focused_discovery import board_evidence, candidate_sources, discovery_plan, run_focused
from jobwatch.postgres.migrate import migrate

ACTOR, NAME, IMAGE = 'operator:m6e-evaluation', 'jobwatch-m6e-evaluation', 'jobwatch-postgres-vector:17.11-0.8.7'
SIZES = {'general': 80, 'technology': 40, 'known': 60, 'ambiguous': 28}
SEED = 20261225
SYSTEMS = {'workday': r'myworkday(jobs|site)\.com', 'successfactors': r'successfactors\.(com|eu)|jobs2web\.com', 'oracle': r'oraclecloud\.com', 'taleo': r'taleo\.net',
           'teamtailor': r'teamtailor\.com', 'pinpoint': r'pinpointhq\.com', 'icims': r'icims\.com', 'eightfold': r'eightfold\.ai', 'dayforce': r'dayforcehcm\.com',
           'bamboohr': r'bamboohr\.com', 'smartrecruiters': r'smartrecruiters\.com', 'greenhouse': r'greenhouse\.io', 'workable': r'workable\.com', 'ashby': r'ashbyhq\.com',
           'lever': r'lever\.co', 'personio': r'personio\.(com|de)', 'recruitee': r'recruitee\.com', 'networx': r'networxrecruitment\.com', 'tribepad': r'tribepad\.com',
           'jobtrain': r'jobtrain\.co\.uk', 'eploy': r'eploy\.(net|co\.uk)', 'hireful': r'hireful\.co\.uk', 'amris': r'amris\.com', 'cezanne': r'cezannehr\.com'}


def draw(work, register, techlist, earlier):
    """Known boards and name collisions come from the offline test, the rest at random. Nobody from an earlier pilot."""
    used = {site(e['seed']) for f in earlier for e in json.loads(f.read_text())}
    people, rng, chosen = defaultdict(dict), random.Random(SEED), []
    for f, stratum in ((register, 'general'), (techlist, 'technology')):
        data = json.loads(f.read_text())
        for d, name in data['population'].items():
            if d not in used:
                people[stratum].setdefault(d, {'name': name, 'known_boards': [], 'on_list': []})
        for r in data['rows']:
            e = people[stratum].get(r['site'])
            if e is None:
                continue
            if r['kind'] == 'missed':
                e['known_boards'] += [f"{r['provider']}:{b}" for b in r['boards']]
            elif r['kind'] == 'same website':
                e['known_boards'].append(f"{r['provider']}:{r['board']}")
            elif r['provider'] in ('ashby', 'lever'):
                e['on_list'].append(f"{r['provider']}:{r['board']}")
    pool = {**people['technology'], **people['general']}
    groups = {'known': [d for d, e in pool.items() if e['known_boards']],
              'ambiguous': [d for d, e in people['general'].items() if e['on_list'] and not e['known_boards']]}
    taken = set(groups['known']) | set(groups['ambiguous'])
    groups |= {s: [d for d in people[s] if d not in taken and not pool[d]['known_boards']] for s in ('general', 'technology')}
    seen = set()
    for stratum in ('known', 'ambiguous', 'general', 'technology'):
        members = sorted(d for d in groups[stratum] if d not in seen)
        # Every unseen Ashby or Lever board first: there are few, and only they test proof in both directions.
        first = [d for d in members if stratum == 'known' and any(b.startswith(('ashby:', 'lever:')) for b in pool[d]['known_boards'])]
        rest = [d for d in members if d not in first]
        for d in (first + rng.sample(rest, min(max(0, SIZES[stratum] - len(first)), len(rest))))[:SIZES[stratum]]:
            seen.add(d)
            chosen.append({'id': f'V{len(chosen) + 1:03}', 'stratum': stratum, 'seed': f'https://www.{d}/', **pool[d]})
    out = work / 'employers.json'
    out.write_text(json.dumps(chosen, indent=1))
    print(dict(Counter(e['stratum'] for e in chosen)), 'available', {s: len(g) for s, g in groups.items()})


def start(work):
    sock = work / 'sock'
    sock.mkdir(mode=0o777)
    sock.chmod(0o777)  # the parent directory stays private
    subprocess.run(['docker', 'run', '-d', '--pull', 'never', '--name', NAME, '--network', 'none', '-e', 'POSTGRES_HOST_AUTH_METHOD=trust',
                    '-v', f'{sock.resolve()}:/var/run/postgresql', IMAGE], check=True, stdout=subprocess.DEVNULL)
    for _ in range(120):
        if not subprocess.run(['docker', 'exec', NAME, 'pg_isready', '-q', '-h', '127.0.0.1', '-U', 'postgres']).returncode:
            break
        time.sleep(.5)
    root = Path(__file__).parents[3] / 'sql/postgresql'
    for db, sql in (('postgres', 'CREATE DATABASE jobwatch;'), ('jobwatch', (root / 'bootstrap.sql').read_text()),
                    ('jobwatch', (root / 'embedding_access.sql').read_text()), ('jobwatch', (root / 'vector_extension.sql').read_text())):
        subprocess.run(['docker', 'exec', '-i', NAME, 'psql', '-Xqv', 'ON_ERROR_STOP=1', '-U', 'postgres', '-d', db], input=sql, text=True, check=True)
    with connect(m5.config(work, 'jobwatch_migrator')) as conn:
        print('migrations', len(migrate(conn)))


def plan_for(conn, employer, e):
    """The default full run. For name collisions the colliding boards are read whatever the site says, to test for wrong matches."""
    plan = discovery_plan(conn, employer, guess=True)
    urls = {'https://jobs.ashbyhq.com/' + b if p == 'ashby' else 'https://jobs.lever.co/' + b for p, b in (x.split(':', 1) for x in e['on_list'])}
    first = [(u, 'listed_name') for u in sorted(urls)] if e['stratum'] == 'ambiguous' else []
    rest = [(u, why) for u, why in plan.boards if u.lower() not in {x for x, _ in first}]
    # Eight workers share the two board hosts, so waiting for a turn needs more than the default two minutes.
    return replace(plan, boards=tuple(first + rest)[:plan.board_checks], time_limit_ms=300_000)


def void(work):
    """Runs cut short by our own connection. They stay stored, are left out of the report and may be repeated."""
    f = work / 'void.json'
    return set(json.loads(f.read_text())) if f.exists() else set()


def run(work, approval, transport=None):
    employers = work / 'employers.json'
    budget, people = Budget(work, employers, approval), json.loads(employers.read_text())
    pacer = HostPacer(transport or PublicTransport())
    with connect(m5.config(work, 'jobwatch_owner')) as conn:
        ids = {e['id']: employer_row(conn, e) for e in people}
        done = {r['employer'] for r in conn.execute('SELECT p.employer,r.acquisition_run_id id FROM jobwatch.acquisition_runs r JOIN jobwatch.acquisition_plans p ON p.acquisition_plan_id=r.plan')
                if str(r['id']) not in void(work)}
    ended = []

    def one(e):
        if ids[e['id']] in done:
            return e['id'], 'already run'  # repeated only when our own connection failed
        if pacer.offline:
            return e['id'], 'not started: connection lost'
        with connect(m5.config(work, 'jobwatch_collector')) as conn:
            plan = plan_for(conn, ids[e['id']], e)
            if not budget.add(e['id'], requests=plan.request_limit):
                return e['id'], 'not started: approved budget would be exceeded'
            r = run_focused(conn, plan, actor=ACTOR, transport=pacer)
        ended.append((pacer.clock(), str(r['run_id'])))
        budget.add(e['id'] + ' unused', requests=r['requests'] - plan.request_limit)
        return e['id'], r['reason']
    order = random.Random(SEED).sample(people, len(people))  # an early stop still leaves every stratum represented
    with ThreadPoolExecutor(8) as pool:
        for ident, result in pool.map(one, order):
            print(ident, result, flush=True)
    if pacer.offline:
        # Anything that ended after the last answer from any site may have been cut short.
        (work / 'void.json').write_text(json.dumps(sorted(void(work) | {r for at, r in ended if at >= pacer.last_answer})))
    print('requests', budget.used['requests'], 'refusing hosts', len(pacer.refused), 'connection lost' if pacer.offline else '')


def report(work):
    people, rows, totals = json.loads((work / 'employers.json').read_text()), [], defaultdict(Counter)
    with connect(m5.config(work, 'jobwatch_owner')) as conn:
        for e in people:
            found = conn.execute("""SELECT r.acquisition_run_id id,(SELECT count(*) FROM jobwatch.fetch_attempts f WHERE f.run=r.acquisition_run_id) requests,
                (SELECT count(*) FROM jobwatch.fetch_attempts f WHERE f.run=r.acquisition_run_id AND f.purpose='board_page') board_pages,
                EXISTS(SELECT 1 FROM jobwatch.fetch_attempts f JOIN jobwatch.captured_representations c ON c.origin_attempt=f.fetch_attempt_id
                  JOIN jobwatch.document_versions d ON d.origin_capture=c.captured_representation_id WHERE f.run=r.acquisition_run_id AND f.purpose<>'board_page') readable
                FROM jobwatch.acquisition_runs r JOIN jobwatch.acquisition_plans p ON p.acquisition_plan_id=r.plan JOIN jobwatch.employers x ON x.id=p.employer
                WHERE x.slug=%s AND r.acquisition_run_id::text<>ALL(%s)""", ('pilot-' + e['id'].lower(), list(void(work)))).fetchone()
            t = totals[e['stratum']]
            t['employers'] += 1
            if found is None:
                t['not run'] += 1
                continue
            links = {r['uri'] for r in conn.execute("""SELECT DISTINCT dest.uri FROM jobwatch.link_occurrences l JOIN jobwatch.resources dest ON dest.resource_id=l.destination
                JOIN jobwatch.document_versions d ON d.document_version_id=l.document JOIN jobwatch.captured_representations c ON c.captured_representation_id=d.origin_capture
                WHERE c.run=%s""", (found['id'],)).fetchall()}
            boards = board_evidence(conn, found['id'])
            systems = sorted(k for k, pattern in SYSTEMS.items() if any(re.search(r'^https?://[^/]*' + pattern, u) for u in links))
            own = any(not c['board_address'] for c in candidate_sources(conn, found['id']))
            kinds = Counter(b['evidence'] for b in boards.values())
            t['site readable'] += found['readable']
            t['requests'] += found['requests']
            t['board pages read'] += found['board_pages']
            for kind in ('both_ways', 'site_only', 'board_only', 'conflict', 'other_site'):
                t['employers with ' + kind] += kinds[kind] > 0
            t['several boards'] += sum(b['evidence'] in ('both_ways', 'site_only', 'board_only') for b in boards.values()) > 1
            t['known board found'] += any(boards.get(k, {}).get('evidence') in ('both_ways', 'site_only', 'board_only') for k in e['known_boards'])
            t['known board proven both ways'] += any(boards.get(k, {}).get('evidence') == 'both_ways' for k in e['known_boards'])
            t['any job system linked'] += bool(systems)
            t['own job page seen'] += own
            t['nothing found'] += not systems and not own and not (kinds['both_ways'] or kinds['board_only'])
            t.update('system ' + s for s in systems)
            rows.append({**e, 'systems': systems, 'own_job_page': own, 'readable': found['readable'], 'requests': found['requests'], 'verdict': '',
                         'boards': {k: {x: b[x] for x in ('evidence', 'picked_because', 'named_on', 'website')} for k, b in boards.items() if b['evidence'] != 'not_confirmed'}})
    for stratum, t in totals.items():
        print(stratum, json.dumps(t, indent=1))
    if rows:
        print('requests per employer: median', statistics.median(r['requests'] for r in rows), 'highest', max(r['requests'] for r in rows))
    (work / 'judge.json').write_text(json.dumps(rows, indent=1, default=str))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--work', type=Path, required=True)
    sub = p.add_subparsers(dest='cmd', required=True)
    d = sub.add_parser('draw')
    d.add_argument('register', type=Path)
    d.add_argument('techlist', type=Path)
    d.add_argument('--earlier', type=Path, nargs='*', default=())
    sub.add_parser('start')
    sub.add_parser('run').add_argument('approval', type=Path)
    sub.add_parser('report')
    a = p.parse_args()
    if a.cmd == 'draw':
        draw(a.work, a.register, a.techlist, a.earlier)
    elif a.cmd == 'run':
        run(a.work, a.approval)
    else:
        {'start': start, 'report': report}[a.cmd](a.work)


if __name__ == '__main__':
    main()
