"""Workday boards are asked last, spaced out, and not at all after one is rate limited."""
from contextlib import nullcontext
import unittest

try:
    from jobwatch.postgres import orchestrator
    from jobwatch.postgres.publisher import CollectionError
except ImportError:  # the database driver is optional offline
    orchestrator = None

SOURCES = [{'id': i, 'provider': p, 'board': b, 'region': 'global'} for i, p, b in (
    (1, 'workday', 'one.wd3.Jobs'), (2, 'workday', 'two.wd5.Jobs'), (3, 'greenhouse', 'x'), (4, 'workday', 'three.wd1.Jobs'))]


class Connection:
    def execute(self, sql, args=()):
        rows = [dict(s) for s in SOURCES] if 'FROM jobwatch.sources' in sql else []
        return type('R', (), {'fetchall': lambda _: rows, 'fetchone': lambda _: None})()


@unittest.skipIf(orchestrator is None, 'psycopg is not installed')
class WorkdayPacingTests(unittest.TestCase):
    def run_scan(self, limited=()):
        asked, skipped, pauses = [], [], []

        class Collector:
            def _connection(self):
                return nullcontext(Connection())

            def collect_source(self, source_id, **_):
                asked.append(source_id)
                if source_id in limited:
                    error = CollectionError.__new__(CollectionError)
                    Exception.__init__(error, 'limited')
                    error.run_id, error.outcome, error.sqlstate, error.reason = None, 'failed', None, 'rate_limited'
                    raise error
                return None, 'published'

            def record_not_asked(self, source_id):
                skipped.append(source_id)
                return None, 'failed'

        orchestrator.collect_monitored(Collector(), pause=pauses.append)
        return asked, skipped, pauses

    def test_boards_are_last_and_spaced(self):
        self.assertEqual(self.run_scan(), ([3, 1, 2, 4], [], [orchestrator.WORKDAY_GAP_S] * 2))

    def test_one_rate_limit_stops_the_rest(self):
        self.assertEqual(self.run_scan(limited={1}), ([3, 1], [2, 4], []))


if __name__ == '__main__':
    unittest.main()
