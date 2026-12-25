"""Fifth bounded pilot: guess an employer's board from its name and website, accept it only on a link back. No database, no model.

  run EMPLOYERS APPROVAL   every guess at Ashby and Lever, one request per second per host; resumes; stops a host that refuses
  report EMPLOYERS         counts and employer IDs only
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import json
from pathlib import Path
import threading

from pilot_m6c import Budget, Checked
from jobwatch.discovery.board_guess import PROVIDERS, board_names, check


def run(work, employers, approval):
    budget, people = Budget(work, employers, approval), json.loads(employers.read_text())
    out, lock = work / 'pilot-guesses.jsonl', threading.Lock()
    done = {(r['id'], r['provider'], r['board']) for r in map(json.loads, out.read_text().splitlines())} if out.exists() else set()

    def provider_run(provider):   # one worker per host, so the pause in Checked is the host's rate
        get, n = Checked(10 ** 6), 0
        for e in people:
            for board in board_names(e['name'], e['seed']):
                if (e['id'], provider, board) in done:
                    continue
                before = get.requests
                if not budget.add(f'{e["id"]} {provider}', requests=3):
                    return provider, n, 'request limit'
                guess = check(provider, board, [f'https://{h}/' for h in e['hosts']], get_bytes=get)
                budget.add(f'{e["id"]} {provider} unused', requests=get.requests - before - 3)
                n += 1
                with lock, out.open('a') as f:
                    f.write(json.dumps({'id': e['id'], **asdict(guess), 'http': get.log[-1][1:]}, default=str) + '\n')
                if get.log[-1][1] in (401, 403, 429, 503) or get.log[-1][2] == 'robots':
                    return provider, n, f'stopped: {get.log[-1]}'
        return provider, n, 'finished'
    with ThreadPoolExecutor(len(PROVIDERS)) as pool:
        for r in pool.map(provider_run, PROVIDERS):
            print(*r, flush=True)


def report(work, employers):
    people = {e['id']: e for e in json.loads(employers.read_text())}
    rows = [json.loads(x) for x in (work / 'pilot-guesses.jsonl').read_text().splitlines()]
    print('guesses', len(rows), dict(Counter((r['provider'] + ' ' + r['status']) for r in rows)))
    groups = {}
    for i, e in people.items():
        mine = [r for r in rows if r['id'] == i]
        known = {k.lower() for k in e['known_boards']}
        hit = {f'{r["provider"]}:{r["board"]}'.lower(): r['status'] for r in mine}
        ok = {k for k, s in hit.items() if s == 'same_site'}
        g = groups.setdefault(e['stratum'], Counter())
        g['employers'] += 1
        g['known board confirmed'] += bool(ok & known)
        g['known board confirmed, website name alone'] += bool(ok & known & {f'{p}:{b}' for p in PROVIDERS for b in board_names('', e['seed'])})
        g['other board confirmed'] += bool(ok - known)
        g['nothing confirmed'] += not ok
        g['another company at a guessed name'] += 'other_site' in hit.values()
        for k in known & set(hit):
            g['known board guessed: ' + hit[k]] += 1
        if ok - known or any(hit.get(k, 'same_site') != 'same_site' for k in known):
            print(i, 'known', {k: hit.get(k, 'not guessed') for k in sorted(known)}, 'also confirmed', len(ok - known))
    for k, g in groups.items():
        print(k, json.dumps(g, indent=1))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('cmd', choices=('run', 'report'))
    p.add_argument('employers', type=Path)
    p.add_argument('approval', type=Path, nargs='?')
    a = p.parse_args()
    run(a.work, a.employers, a.approval) if a.cmd == 'run' else report(a.work, a.employers)
