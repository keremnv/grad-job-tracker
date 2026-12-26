"""Compare crawl rules on saved sites: this branch against an earlier source tree, and two page caps that were not adopted. No network.

  git archive 8b40136 src | tar -x -C BASE_DIR
  replay_rules.py SITES_DIR... --base BASE_DIR/src [--jobs N]

Sites from the independent evaluation run with their stored plan, so boards on file and guesses count. The older pilots run crawl-only, because
their plans predate board pages. A page nobody saved is answered as a transport failure and counted.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]


def child(files, caps):
    """Runs in a process of its own, so that each source tree is imported cleanly."""
    sys.path[:0] = [os.environ['RULES_SRC'], str(HERE), str(ROOT / 'tests')]
    from jobwatch.discovery import focused as F
    import replay_engines as R
    assert Path(F.__file__).is_relative_to(os.environ['RULES_SRC'])
    from test_focused_discovery import FakeClock, Recorder

    class Capped(F.Crawler):
        """At most `cap` chosen pages in one folder, or only in folders named after jobs."""
        cap, only_jobs = 0, False

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.taken = Counter()

        def page(self, url, decision, purpose='page'):
            folder = F.urlsplit(url).path.strip('/').lower().split('/')[:-1]
            if purpose == 'page' and decision is not None and folder and (not self.only_jobs or F.JOB_FOLDER.fullmatch(folder[-1])):
                self.taken[F.urlsplit(url).hostname, *folder] += 1
                if self.taken[F.urlsplit(url).hostname, *folder] > self.cap:
                    return None, None, None
            return super().page(url, decision, purpose)

    arms = {'as written': (F.Crawler, {})}
    if caps:
        arms |= {'3 pages per folder': (Capped, {'cap': 3}), '5 pages per folder': (Capped, {'cap': 5}), '1 page per job folder': (Capped, {'cap': 1, 'only_jobs': True})}
    for file in files:
        e, plan, pages = R.load(Path(file))
        if e['plan'].get('board_checks'):
            p = e['plan']
            plan = F.Plan(1, p['seed'], tuple(p['hosts']), request_limit=p['request_limit'], time_limit_ms=900_000,
                          boards=tuple(tuple(b) for b in p['boards']), board_checks=p['board_checks'])
        for name, (cls, settings) in arms.items():
            clock, store, transport = FakeClock(), Recorder(), R.Saved(pages)
            run = type('Arm', (cls,), settings)(plan, store, transport, F.KeywordScorer(), clock=clock, sleep=clock.sleep).run()
            by_site = {k for _, k in store.candidates if not k.startswith('page of ')}
            by_board = {k for k, v in run['board_pages'].items() if v == 'same_site'}
            away = set()
            if hasattr(F, 'elsewhere'):
                away = {x for _, page in store.pages for link in page.links if link.tag in ('a', 'feed')
                        and (x := F.elsewhere(link.url, link.anchor, link.tag, set(plan.hosts)))}
            print(json.dumps({'id': e['id'], 'group': e['stratum'], 'arm': name, 'known': sorted(e['known']), 'boards': sorted(by_site | by_board),
                              'requests': run['requests'], 'unsaved': sum(u not in pages for u in transport.calls), 'other systems': sorted({s for _, s in away if s}),
                              'careers link to another site': any(k == 'other_site' for k, _ in away)}))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('paths', nargs='+')
    p.add_argument('--base', type=Path, required=True)
    p.add_argument('--jobs', type=int, default=6)
    a = p.parse_args()
    files = sorted(str(f) for d in a.paths for f in Path(d).glob('*.pickle'))

    def start(job):
        tree, src, part = job
        done = subprocess.run([sys.executable, __file__, '--child', str(int(tree == 'before')), *part], env={**os.environ, 'RULES_SRC': str(src.resolve())},
                              capture_output=True, text=True, cwd=ROOT)
        if done.returncode:
            raise SystemExit(done.stderr[-2000:])
        return [{**json.loads(line), 'tree': tree} for line in done.stdout.splitlines()]
    jobs = [(t, s, files[i::a.jobs]) for t, s in (('before', a.base), ('now', ROOT / 'src')) for i in range(a.jobs)]
    with ThreadPoolExecutor(a.jobs) as pool:
        rows = [r for part in pool.map(start, jobs) for r in part]
    first = {r['id']: r for r in rows if (r['tree'], r['arm']) == ('before', 'as written')}
    out, changed = defaultdict(Counter), []
    for r in rows:
        for group in ('all', r['group']):
            c = out[group, r['tree'], r['arm']]
            c.update({'sites': 1, 'sites with a known board': bool(r['known']), 'known board found': bool(set(r['known']) & set(r['boards'])), 'any board': bool(r['boards']),
                      'requests': r['requests'], 'unsaved pages asked for': r['unsaved'], 'no board, but another job system named': bool(r['other systems'] and not r['boards']),
                      'careers link to another site': r['careers link to another site']})
            c.update({'system ' + s: 1 for s in r['other systems']})
        if r['boards'] != first[r['id']]['boards']:
            changed.append((r['id'], r['tree'], r['arm'], 'gained' if set(r['boards']) - set(first[r['id']]['boards']) else 'lost',
                            'known' if set(r['known']) & (set(r['boards']) ^ set(first[r['id']]['boards'])) else 'not in the known list'))
    print(json.dumps({'counts': {' | '.join(k): dict(v) for k, v in sorted(out.items())}, 'sites whose boards changed': sorted(changed)}, indent=1))


if __name__ == '__main__':
    child(sys.argv[3:], sys.argv[2] == '1') if sys.argv[1:2] == ['--child'] else main()
