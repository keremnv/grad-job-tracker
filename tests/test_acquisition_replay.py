"""The engine replay on synthetic sites: which project rules each Scrapy setup keeps. No network or database; the measured sites stay private."""
import importlib.util
import json
from pathlib import Path
import pickle
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'docs/ontology/m6/workstreams/acquisition/replay_engines.py'
ROOT = 'https://example.org/'
BOARD = '<a href="https://jobs.ashbyhq.com/example">Jobs</a>'


def saved(body, kind='text/html', status=200):
    body = body.encode()
    return status, {'headers': [('content-type', kind)], 'omitted_names': []}, body, True, None, len(body)


ALLOW = saved('User-agent: *\nDisallow: /careers/private', 'text/plain')
SITES = {
    'plain': {'robots.txt': ALLOW, '': saved('<a href="/careers">Careers</a>'), 'careers': saved(BOARD)},
    'disallowed': {'robots.txt': ALLOW, '': saved('<a href="/careers/private">Careers</a>'), 'careers/private': saved(BOARD)},
    'refused_robots': {'robots.txt': saved('no', status=403), '': saved(BOARD)},
    'challenge_robots': {'robots.txt': saved('<html>challenge</html>'), '': saved(BOARD)},
    'refused_page': {'robots.txt': ALLOW, '': saved('<a href="/careers">Careers</a><a href="/careers/jobs">Jobs</a>'), 'careers': saved('no', status=403), 'careers/jobs': saved(BOARD)},
    'budget': {'robots.txt': ALLOW, '': saved(''.join(f'<a href="/careers/{n}">Job {n}</a>' for n in range(40))), **{f'careers/{n}': saved(f'Job {n}') for n in range(40)}},
}


@unittest.skipUnless(importlib.util.find_spec('scrapy') and importlib.util.find_spec('protego'), 'install the crawler-evaluation extra')
class EngineReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder:
            files = []
            for name, pages in SITES.items():
                files.append(Path(folder, name + '.pickle'))
                files[-1].write_bytes(pickle.dumps({'id': name, 'name': name, 'stratum': 'synthetic', 'known': ['ashby:example'], 'ended': None, 'order': [],
                                                    'plan': {'seed': ROOT, 'hosts': ['example.org']}, 'pages': {ROOT + p: r for p, r in pages.items()}}))
            running = {arm: subprocess.Popen([sys.executable, str(SCRIPT), '--one', arm, *map(str, files)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                       for arm in ('m6e', 'standard', 'guarded', 'policy')}
            cls.rows = {}
            for arm, process in running.items():
                out, err = process.communicate(timeout=60)
                if process.returncode:
                    raise AssertionError(err)
                cls.rows[arm] = {(r := json.loads(line))['id']: r for line in out.splitlines()}

    def test_project_policy_survives_only_where_it_is_supplied(self):
        for arm in ('m6e', 'guarded', 'policy'):
            for site, row in self.rows[arm].items():
                with self.subTest(arm=arm, site=site):
                    self.assertEqual(row['forbidden'], 0)
                    self.assertEqual(row['fetches'], self.rows['m6e'][site]['fetches'])
                    self.assertEqual(row['candidates'], self.rows['m6e'][site]['candidates'])
        self.assertEqual({s for s, r in self.rows['m6e'].items() if r['candidates']}, {'plain'})

    def test_stock_robots_handling_reads_sites_that_refused(self):
        stock = self.rows['standard']
        self.assertEqual({s for s, r in stock.items() if r['forbidden']}, {'refused_robots', 'challenge_robots'})

    def test_request_budget_includes_robots(self):
        for arm, rows in self.rows.items():
            with self.subTest(arm=arm):
                self.assertLessEqual(len(rows['budget']['fetches']), 24)


if __name__ == '__main__':
    unittest.main()
