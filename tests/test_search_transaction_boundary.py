"""Regression: Python ranking must not run while a DB transaction is open.

Simulates PostgreSQL idle-in-transaction termination (25P03): once BM25
ranking has started, any further SQL on the same connection is killed.
Fetching every corpus before any ranking (fetch_search/build_search_result)
must therefore succeed where the interleaved order failed.
"""
import unittest
from uuid import uuid4

from jobwatch.postgres import research
from jobwatch.postgres.read_tools import ReadTools
from jobwatch.search import BM25


class IdleKilled(Exception):
    sqlstate = '25P03'


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


def posting_row(title, description):
    return {'version_id': uuid4(), 'posting_key': 'x:1', 'is_current': True,
            'origin': 'collector', 'normalizer_version': 'v1', 'version_observed_at': None,
            'evidence_sha256': '0' * 64, 'company': 'Co', 'title': title, 'posting_url': None,
            'location_text': 'London', 'department': '', 'team': '',
            'description_text': description, 'status': 'listed', 'verdict': 'review',
            'last_seen_at': None, 'last_success_at': None, 'stale': False,
            'last_attempt_status': 'published', 'absence_safe': True}


def discovery_row(key, title, text):
    return {'candidate_key': key, 'snapshot_id': uuid4(), 'is_current': True,
            'provider': 'greenhouse', 'board': 'test', 'native_id': key, 'company': 'Co',
            'title': title, 'posting_url': None, 'location_text': 'London', 'department': '',
            'team': '', 'verdict': 'review', 'state': 'active', 'rules_version': 'v1',
            'discovery_mechanisms': [], 'linked_posting_key': None,
            'evidence_completeness': 'full', 'evidence_retention_policy': 'retained',
            'evidence_sha256': '0' * 64, 'first_observed_at': None, 'last_observed_at': None,
            'observation_count': 1, 'effective_text': text,
            'corroboration_status': None, 'target_binding_status': None, 'last_corroborated_at': None}


class DispatchConn:
    """Returns fabricated rows per SQL target; dies once ranking has begun."""

    def __init__(self):
        self.rank_started = False
        self.calls = 0

    def execute(self, sql, params=None):
        if self.rank_started:
            raise IdleKilled('idle-in-transaction timeout')
        self.calls += 1
        if 'to_regclass' in sql:
            return FakeResult([{'name': 'present'}])
        if 'has_table_privilege' in sql and 'embedding_chunks' in sql:
            return FakeResult([{'ok': False}])
        if 'has_table_privilege' in sql:
            return FakeResult([{'ok': True}])
        if 'count(*)' in sql and 'posting_versions' in sql:
            return FakeResult([{'n': 2}])
        if 'FROM jobwatch.posting_versions' in sql:
            return FakeResult([posting_row('Data Engineer', 'lloyds data science python'),
                               posting_row('Accountant', 'senior accountant finance')])
        if 'FROM jobwatch.discovery_candidates' in sql:
            return FakeResult([discovery_row('cand:1', 'Data Role', 'lloyds data science role'),
                               discovery_row('cand:2', 'Chef', 'kitchen chef cooking')])
        if 'FROM jobwatch.research_agent_evidence' in sql:
            return FakeResult([])
        raise AssertionError(f'Unexpected SQL: {sql[:80]}')


class SearchTransactionBoundaryTests(unittest.TestCase):
    def setUp(self):
        self._orig_rank = BM25.rank

        def rank_spy(index, query, limit=None):
            # Ranking is Python work; the simulated server kills the session
            # if SQL follows it inside the same transaction.
            for conn in self._conns:
                conn.rank_started = True
            return self._orig_rank(index, query, limit)

        self._conns = []
        BM25.rank = rank_spy
        self.addCleanup(lambda: setattr(BM25, 'rank', self._orig_rank))

    def conn(self):
        c = DispatchConn()
        self._conns.append(c)
        return c

    def test_scope_all_bm25_fetches_before_any_ranking(self):
        result = research.search(self.conn(), 'data science', method='bm25', scope='all', limit=5)
        self.assertEqual(result['search_scope'], 'all')
        self.assertTrue(result['items'])
        self.assertTrue(result['discovery_items'])
        self.assertIn('agent_evidence_items', result)

    def test_scope_all_repeated_searches_succeed(self):
        for _ in range(2):
            result = research.search(self.conn(), 'data science', method='bm25', scope='all', limit=5)
            self.assertTrue(result['items'])

    def test_build_phase_issues_no_sql(self):
        conn = self.conn()
        prepared = research.fetch_search(conn, 'data science', method='bm25', scope='all', limit=5)
        calls_after_fetch = conn.calls
        result = research.build_search_result(prepared)
        self.assertEqual(conn.calls, calls_after_fetch)
        self.assertTrue(result['items'])


class ErrorClassificationTests(unittest.TestCase):
    def test_idle_in_transaction_timeout_is_timeout_not_invalid_argument(self):
        core = ReadTools()

        def boom(**_kwargs):
            raise IdleKilled('terminating connection due to idle-in-transaction timeout')

        core.search = boom
        result = core.call('search', {'query': 'x', 'scope': 'all', 'limit': 15})
        self.assertFalse(result['ok'])
        self.assertEqual(result['error']['code'], 'timeout')
        self.assertEqual(result['error']['sqlstate'], '25P03')

    def test_bm25_disabled_in_mcp_read_path(self):
        core = ReadTools()
        for args in ({'query': 'x', 'method': 'bm25'},
                     {'query': 'x', 'method': 'hybrid', 'lexical_method': 'bm25'}):
            result = core.call('search', args)
            self.assertFalse(result['ok'])
            self.assertEqual(result['error']['code'], 'invalid_arguments')

    def test_statement_timeout_still_timeout_and_syntax_still_sql_error(self):
        core = ReadTools()
        for state, expected in (('57014', 'timeout'), ('42703', 'sql_error')):
            def boom(_s=state, **_kwargs):
                exc = Exception('driver detail must not leak')
                exc.sqlstate = _s
                raise exc
            core.search = boom
            result = core.call('search', {'query': 'x'})
            self.assertEqual(result['error']['code'], expected)
            self.assertNotIn('driver detail', str(result))


if __name__ == '__main__':
    unittest.main()
