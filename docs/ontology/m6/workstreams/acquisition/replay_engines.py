"""Paired offline replay of crawl engines on the same saved sites, seeds, hosts, limits, ranking and parser. No network, no database.

  replay_engines.py PRIVATE_SITES_DIR... --out PRIVATE.json [--jobs 4]     prints counts only
  replay_engines.py --one ARM FILE...                                      used by the parent process; one JSON line per site

  m6e        jobwatch.discovery.focused.Crawler, the runtime baseline
  standard   M6f probe, stock Scrapy robots and redirect middleware (scrapy_framework_probe.py)
  guarded    M6f probe, Scrapy scheduler, every fetch through Crawler.page
  policy     Scrapy with project policy in its extension points (scrapy_policy_arm.py)

Crawl only, 24 requests: the Scrapy arms have no board checks, guesses or quick mode, so those are off for every arm.
A page the live run never fetched is answered as a transport failure and counted as `unsaved`; an arm that leaves the recorded path is therefore
judged on less than it would see live. Every arm is timed alone in its own process, after loading.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import pickle
import resource
import subprocess
import sys
import time
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'tests'), str(HERE.parents[1]), str(HERE)]
ARMS = ('m6e', 'standard', 'guarded', 'policy')


class Saved:
    """The recorded response, cut at the caller's byte limit as the live transport would."""
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def fetch(self, url, *, byte_limit, deadline):
        from dataclasses import replace
        from jobwatch.postgres.acquisition_http import Response
        self.calls.append(url)
        r = self.pages.get(url)
        if r is None:
            return Response(None, {'headers': [], 'omitted_names': []}, None, False, 'not_saved')
        if r.nbytes > byte_limit and r.body is not None:
            return replace(r, body=r.body[:byte_limit], complete=False, reason='byte_limit', received_bytes=byte_limit)
        return r


def load(path):
    from jobwatch.discovery.focused import Plan
    from jobwatch.postgres.acquisition_http import Response
    e = pickle.loads(Path(path).read_bytes())
    pages = {u: Response(s, m, b, c, r, n) for u, (s, m, b, c, r, n) in e['pages'].items()}
    return e, Plan(1, e['plan']['seed'], tuple(e['plan']['hosts'])), pages


def forbidden(plan, pages, fetches):
    """Fetches the project's rules do not allow, judged from the saved robots.txt alone and so the same way for every arm."""
    from jobwatch.discovery.focused import Crawler
    from test_focused_discovery import FakeClock, Recorder
    clock = FakeClock()
    judge = Crawler(plan, Recorder(), Saved(pages), clock=clock, sleep=clock.sleep)
    judge.deadline = clock() + 1e6
    return sum(1 for u in fetches if urlsplit(u).path != '/robots.txt' and (not plan.in_scope(u) or not judge.allowed(u)))


def evidence(store):
    """What would be stored: captures in order, each page's links with their exact quotes, candidates, and every ranked choice with its alternatives."""
    return ([e for e in store.events if e[0] in ('reserve', 'record')], [(u, [(x.url, x.ordinal, x.quote) for x in p.links]) for u, p in store.pages],
            store.candidates, store.selected, [b[0] for b in store.batches])


def reference(plan, pages):
    from jobwatch.discovery.focused import Crawler, KeywordScorer
    from test_focused_discovery import FakeClock, Recorder
    clock, store, transport = FakeClock(), Recorder(), Saved(pages)
    r = Crawler(plan, store, transport, KeywordScorer(), clock=clock, sleep=clock.sleep).run()
    return {'fetches': transport.calls, 'candidates': sorted({k for _, k in store.candidates}), 'reason': r['reason'], 'paced_seconds': clock.t - 100}, store


def one(arm, files):
    sites = [(load(f)) for f in files]
    if arm in ('standard', 'guarded'):
        import scrapy_framework_probe as probe
        items = [probe.Fixture(e['id'], pages, plan.request_limit, plan.seed, plan.hosts) for e, plan, pages in sites]
        stores = {}

        def keep(fixture, guarded, spider, stats):
            stores[fixture.name] = spider.authority.store if guarded else None
    elif arm == 'policy':
        import scrapy_policy_arm
    began, cpu = time.perf_counter(), time.process_time()
    if arm == 'm6e':
        rows = []
        for e, plan, pages in sites:
            rows.append(reference(plan, pages)[0])
    elif arm == 'policy':
        rows = scrapy_policy_arm.run([(e['id'], plan, pages) for e, plan, pages in sites], Saved)
    else:
        rows = [{'fetches': r['fetches'], 'candidates': r['candidates'], 'reason': r['finish_reason'], 'errors': 0}
                for r in probe.scrapy_comparison(items, (arm == 'guarded',), Saved, keep)]
    wall, cpu = time.perf_counter() - began, time.process_time() - cpu
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    for (e, plan, pages), r in zip(sites, rows, strict=True):
        r.update(id=e['id'], group=e['stratum'], known=e['known'], unsaved=sum(u not in pages for u in r['fetches']),
                 bytes=sum(pages[u].nbytes for u in r['fetches'] if u in pages), forbidden=forbidden(plan, pages, r['fetches']),
                 wall_ms=wall * 1000 / len(sites), cpu_ms=cpu * 1000 / len(sites), peak_mb=peak / 1024)
        if arm == 'guarded':
            r['same_evidence'] = evidence(stores[e['id']]) == evidence(reference(plan, pages)[1])
        print(json.dumps(r), flush=True)


def spawn(arm, files):
    p = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--one', arm, *map(str, files)], capture_output=True, text=True, cwd=ROOT)
    if p.returncode:
        raise SystemExit(f'{arm} failed\n{p.stderr[-3000:]}')
    return [{**json.loads(x), 'arm': arm} for x in p.stdout.splitlines()]


def summary(rows):
    base, out = {r['id']: r for r in rows if r['arm'] == 'm6e'}, {}
    for arm in ARMS:
        mine = [r for r in rows if r['arm'] == arm]
        c = Counter(sites=len(mine))
        for r in mine:
            b, known = base[r['id']], set(r['known'])
            found = set(r['candidates'])
            c['same fetches in the same order as m6e'] += r['fetches'] == b['fetches']
            c['same boards as m6e'] += r['candidates'] == b['candidates']
            c['sites with a known board'] += bool(known)
            c['known board found'] += bool(known & found)
            c['sites where any board is named'] += bool(found)
            c['distinct boards named, summed over sites'] += len(found)
            c['requests'] += len(r['fetches'])
            c['bytes'] += r['bytes']
            c['fetches the rules forbid'] += r['forbidden']
            c['sites with a forbidden fetch'] += r['forbidden'] > 0
            c['unsaved pages asked for'] += r['unsaved']
            c['spider errors'] += r.get('errors', 0)
            c['same stored evidence as m6e'] += r.get('same_evidence', False)
        out[arm] = {**c, 'compute ms per site': round(sum(r['wall_ms'] for r in mine) / len(mine), 1)}
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('dirs', type=Path, nargs='*')
    p.add_argument('--out', type=Path)
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--one', nargs='+')
    a = p.parse_args()
    if a.one:
        return one(a.one[0], a.one[1:])
    files = sorted(f for d in a.dirs for f in d.glob('*.pickle'))
    size = 12  # sites per process; few enough that saved pages stay well inside memory
    work = [(arm, files[i:i + size]) for i in range(0, len(files), size) for arm in ARMS]
    with ThreadPoolExecutor(a.jobs) as pool:
        rows = [r for part in pool.map(lambda w: spawn(*w), work) for r in part]
    a.out.write_text(json.dumps(rows))
    a.out.chmod(0o600)
    for group in ('all', *sorted({r['group'] for r in rows})):
        print(json.dumps({group: summary([r for r in rows if group in ('all', r['group'])])}, indent=1))


if __name__ == '__main__':
    main()
