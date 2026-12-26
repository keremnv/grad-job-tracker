"""Second bounded pilot: from the homepage, Jev against keyword scores on the same employers. Disposable database only.

  crawl EMPLOYERS APPROVAL   Jev run through the real store, then a keyword run that reuses every page already fetched
  compare EMPLOYERS          paired result; prints counts and employer IDs only

Same approval file, budget ledger, limits and politeness as `pilot_m6c.py`; `verify` and `report crawl` there also apply.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import threading
import time
from urllib.parse import urlsplit

import pilot_m6c as base
from pilot_m6c import ACTOR, CRAWL_REQUESTS, MODEL, PRICE, Budget, Keywords, connect, employer_row, m5
from jobwatch.discovery.focused import Crawler, JevScorer, Plan
from jobwatch.discovery.focused_http import PublicTransport
from jobwatch.postgres.focused_discovery import Store


class Traced(Store):
    """The real store; also notes how many requests had been made when each candidate appeared."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.found = []

    def candidate(self, lid, address, decision):
        self.found.append((address.key, self.count))
        return super().candidate(lid, address, decision)

    def job_list(self, lid, decision):
        self.found.append(('own_job_list', self.count))
        return super().job_list(lid, decision)


class Memory:
    """Same interface without a database, because the keyword run must not record fetches that never happened."""
    def __init__(self):
        self.found, self.count = [], 0

    def start(self, plan, model):
        pass

    def reserve(self, *a):
        self.count += 1
        return self.count

    def record(self, *a):
        return None

    def document(self, url, capture, response, page, decision):
        return list(range(len(page.links)))

    def candidate(self, lid, address, decision):
        self.found.append((address.key, self.count))

    def job_list(self, lid, decision):
        self.found.append(('own_job_list', self.count))

    def scores(self, ids, request, receipt, depth):
        return ids

    def select(self, *a):
        return None

    def finish(self, *a):
        pass


class Shared:
    """One transport for both runs: a page is requested once, and real requests to a host stay at least 1 s apart."""
    def __init__(self, inner=None, sleep=time.sleep, clock=time.monotonic):
        self.inner, self.sleep, self.clock = inner or PublicTransport(), sleep, clock
        self.pages, self.last, self.sent = {}, {}, 0

    def fetch(self, url, *, byte_limit, deadline):
        if url not in self.pages:
            host = urlsplit(url).hostname
            self.sleep(max(0, 1 - (self.clock() - self.last.get(host, -9))))
            self.sent += 1
            self.pages[url] = self.inner.fetch(url, byte_limit=byte_limit, deadline=deadline)
            self.last[host] = self.clock()
        return self.pages[url]


def crawl(work, employers, approval):
    budget, people = Budget(work, employers, approval), json.loads(employers.read_text())
    out, lock = work / 'pilot-pairs.jsonl', threading.Lock()
    done = {json.loads(x)['id'] for x in out.read_text().splitlines()} if out.exists() else set()
    with connect(m5.config(work, 'jobwatch_owner')) as conn:
        ids = {e['id']: employer_row(conn, e) for e in people}

    def one(e):
        from jobwatch.resolution.jev import JevClient
        if e['id'] in done:
            return e['id'], 'already run'
        plan = Plan(ids[e['id']], e['seed'], tuple(e['hosts']), request_limit=CRAWL_REQUESTS)
        if not budget.add('pair ' + e['id'], requests=2 * CRAWL_REQUESTS, usd=plan.decision_budget_usd):
            return e['id'], 'not started: budget'
        shared, row = Shared(), {'id': e['id']}
        client = JevClient(api_key=os.environ['OPENROUTER_API_KEY'], base_url='https://openrouter.ai/api', model=MODEL, max_calls=plan.model_calls,
                           usd_limit=plan.decision_budget_usd, usd_per_million=PRICE, ledger_path=work / f'jev-{e["id"]}.jsonl')
        try:
            with connect(m5.config(work, 'jobwatch_collector')) as conn:
                store = Traced(conn, actor=ACTOR + 'm6d')
                row['jev'] = {**Crawler(plan, store, shared, JevScorer(client)).run(), 'found': store.found}
        finally:
            client.close()
        row['sent_jev'] = shared.sent
        store = Memory()
        row['keywords'] = {**Crawler(plan, store, shared, JevScorer(Keywords()), sleep=lambda s: None).run(), 'found': store.found}
        row['sent'] = shared.sent
        budget.add(f'pair {e["id"]} unused', requests=shared.sent - 2 * CRAWL_REQUESTS, usd=client.reserved_usd - plan.decision_budget_usd)
        with lock, out.open('a') as f:
            f.write(json.dumps(row) + '\n')
        return e['id'], row['jev']['reason']
    with ThreadPoolExecutor(8) as pool:   # one worker per employer, and employers never share a host
        for r in pool.map(one, people):
            print(*r, flush=True)


def compare(work, employers):
    people = {e['id']: e for e in json.loads(employers.read_text())}
    rows = [json.loads(x) for x in (work / 'pilot-pairs.jsonl').read_text().splitlines()]
    tally = {a: {'known_board_found': 0, 'any_board': 0, 'own_job_list': 0, 'requests': 0, 'requests_to_known_board': []} for a in ('jev', 'keywords')}
    paired = {'both': 0, 'jev_only': 0, 'keywords_only': 0, 'neither': 0}
    readable = 0
    for r in sorted(rows, key=lambda r: r['id']):
        known, hit = set(people[r['id']]['known_boards']), {}
        readable += r['jev']['requests'] > 2 or bool(r['jev']['found']) or r['jev']['model_batches'] > 0
        for a, t in tally.items():
            at = {}
            for k, n in r[a]['found']:
                at.setdefault(k, n)
            hit[a] = min((n for k, n in at.items() if k in known), default=None)
            t['known_board_found'] += hit[a] is not None
            t['any_board'] += any(k != 'own_job_list' for k in at)
            t['own_job_list'] += 'own_job_list' in at
            t['requests'] += r[a]['requests']
            if hit[a] is not None:
                t['requests_to_known_board'].append(hit[a])
        j, k = hit['jev'] is not None, hit['keywords'] is not None
        paired['both' if j and k else 'jev_only' if j else 'keywords_only' if k else 'neither'] += 1
        print(r['id'], *(f'{a}: {hit[a]} of {r[a]["requests"]} {r[a]["reason"]}' for a in tally), 'other', sorted({k for a in tally for k, _ in r[a]['found']} - known), sep=' | ')
    print(json.dumps({'employers': len(rows), 'readable': readable, 'sent': sum(r['sent'] for r in rows), **tally, 'paired_known_board': paired}, indent=1))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('cmd', choices=('crawl', 'compare'))
    p.add_argument('employers', type=Path)
    p.add_argument('approval', type=Path, nargs='?')
    a = p.parse_args()
    crawl(a.work, a.employers, a.approval) if a.cmd == 'crawl' else compare(a.work, a.employers)
