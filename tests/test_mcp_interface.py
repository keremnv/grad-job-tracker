"""Offline tests for MCP schemas, search parameter resolution, discovery history, and error handling."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
import importlib.util
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from jobwatch import filtering
from jobwatch.postgres import research
from jobwatch.postgres.evidence_tools import EvidenceTools
from jobwatch.postgres.owner_tools import OwnerTools
from jobwatch.postgres.read_tools import ReadTools
from jobwatch.search import tokens

MCP = importlib.util.find_spec('mcp') is not None


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


def _posting_row(title, description):
    return {
        'version_id': uuid4(), 'posting_key': 'gh:co:1', 'is_current': True,
        'origin': 'collector', 'normalizer_version': 'v1', 'version_observed_at': None,
        'evidence_sha256': '0' * 64, 'company': 'Lloyds', 'title': title, 'posting_url': None,
        'location_text': 'London', 'department': '', 'team': '',
        'description_text': description, 'status': 'listed', 'verdict': 'review',
        'last_seen_at': None, 'last_success_at': None, 'stale': False,
        'last_attempt_status': 'published', 'absence_safe': True, 'score': 0.5,
    }


def _discovery_row(key, title, text):
    return {
        'candidate_key': key, 'snapshot_id': uuid4(), 'is_current': True,
        'provider': 'greenhouse', 'board': 'test', 'native_id': key, 'company': 'Lloyds',
        'title': title, 'posting_url': None, 'location_text': 'London', 'department': '',
        'team': '', 'verdict': 'review', 'state': 'active', 'rules_version': 'v1',
        'discovery_mechanisms': [], 'linked_posting_key': None,
        'evidence_completeness': 'complete', 'evidence_retention_policy': 'complete_public_ats',
        'evidence_sha256': '0' * 64, 'first_observed_at': None, 'last_observed_at': None,
        'observation_count': 1, 'effective_text': text,
        'corroboration_status': None, 'target_binding_status': None, 'last_corroborated_at': None,
        'score': 0.5,
    }


def _agent_obs_row(summary, wording=''):
    return {
        'observation_id': uuid4(), 'kind': 'deadline_wording', 'logical_contributor': 'agent',
        'observed_at': None, 'recorded_at': None, 'source_url': 'https://example.org/job/1',
        'posting_key': 'gh:co:1', 'candidate_key': None, 'board_key': None, 'source_id': None,
        'lead_key': None, 'claim_summary': summary, 'observed_wording': wording,
        'candidate_deadline_date': None, 'overall_state': 'claim_corroborated',
        'latest_retrieval_status': 'ok', 'latest_target_binding_status': 'bound_exact_url',
        'latest_wording_status': 'exact_match', 'latest_claim_status': 'corroborated',
        'latest_evidence_completeness': 'complete', 'last_corroborated_at': None,
        'corroboration_attempts': 1, 'has_conflict': False, 'score': 0.4,
    }


class RecordingSearchConn:
    """Fake psycopg connection recording SQL and parameters for search/evidence/schema."""

    def __init__(self, *, postings=None, discovery=None, agent_evidence=None, snapshots_readable=True):
        self.postings = postings if postings is not None else [_posting_row('Graduate Data Scientist', 'Lloyds graduate data science')]
        self.discovery = discovery if discovery is not None else [_discovery_row('cand:1', 'Graduate SWE', 'Lloyds C++ graduate')]
        self.agent_evidence = agent_evidence if agent_evidence is not None else [_agent_obs_row('Lloyds deadline observed')]
        self.snapshots_readable = snapshots_readable
        self.queries: list[tuple[str, object]] = []

    def execute(self, sql, params=None):
        self.queries.append((sql, params))
        if 'to_regclass' in sql:
            name = params[0] if params else ''
            if name == 'jobwatch.discovery_candidate_snapshots' and not self.snapshots_readable:
                return FakeResult([{'name': None}])
            return FakeResult([{'name': name or 'present'}])
        if 'has_table_privilege' in sql:
            if 'embedding_chunks' in sql:
                return FakeResult([{'ok': False}])
            return FakeResult([{'ok': True}])
        if 'count(*)' in sql and 'posting_versions' in sql:
            return FakeResult([{'n': len(self.postings)}])
        if 'FROM jobwatch.posting_versions' in sql:
            return FakeResult([dict(r) for r in self.postings])
        if 'FROM jobwatch.discovery_candidate_snapshots' in sql:
            return FakeResult([dict(r) for r in self.discovery])
        if 'FROM jobwatch.discovery_candidates' in sql:
            return FakeResult([dict(r) for r in self.discovery])
        if 'FROM jobwatch.research_agent_evidence' in sql:
            return FakeResult([dict(r) for r in self.agent_evidence])
        raise AssertionError(f'Unexpected SQL: {sql[:100]}')


class ReadToolsSearchResolutionTests(unittest.TestCase):
    def _tools_with_conn(self, conn):
        tools = ReadTools()

        @contextmanager
        def fake_session():
            yield conn

        tools.session = fake_session
        return tools

    def test_lexical_method_without_method_selects_fts_symbol(self):
        conn = RecordingSearchConn()
        tools = self._tools_with_conn(conn)
        result = tools.call('search', {'query': 'lloyds graduate', 'lexical_method': 'fts_symbol', 'scope': 'all'})
        self.assertTrue(result['ok'], result)
        data = result['data']
        self.assertEqual(data['method'], 'fts_symbol')
        self.assertEqual(data['ranking'], 'postgresql_fts_symbol_ts_rank_cd')
        self.assertEqual(data['ranking_scope'], 'full_corpus_indexed')
        self.assertEqual(data['discovery_meta']['ranking'], 'postgresql_fts_symbol_ts_rank_cd')
        self.assertEqual(data['agent_evidence_meta']['ranking'], 'postgresql_fts_symbol_ts_rank_cd')
        posting_sql = next(sql for sql, _ in conn.queries if 'FROM jobwatch.posting_versions' in sql and 'count(*)' not in sql)
        self.assertIn("websearch_to_tsquery('simple'", posting_sql)

    def test_default_search_uses_bm25_prefiltered_and_reports_method(self):
        conn = RecordingSearchConn()
        tools = self._tools_with_conn(conn)
        result = tools.call('search', {'query': 'lloyds graduate', 'scope': 'all'})
        self.assertTrue(result['ok'], result)
        data = result['data']
        self.assertEqual(data['method'], 'bm25_prefiltered')
        self.assertEqual(data['ranking'], 'postgresql_gin_prefiltered_bm25')
        self.assertEqual(data['ranking_scope'], 'candidate_pool_rerank')
        self.assertEqual(data['agent_evidence_meta']['ranking'], 'postgresql_fts_symbol_or_ts_rank_cd')

    def test_conflicting_method_and_lexical_method_fails_explicitly(self):
        conn = RecordingSearchConn()
        tools = self._tools_with_conn(conn)
        res = tools.call('search', {'query': 'lloyds', 'method': 'bm25_prefiltered', 'lexical_method': 'fts_symbol'})
        self.assertFalse(res['ok'])
        self.assertEqual(res['error']['code'], 'invalid_arguments')
        self.assertIn('Conflicting', res['error'].get('hint', ''))
        self.assertEqual(conn.queries, [])

    def test_matching_method_and_lexical_method_succeeds(self):
        conn = RecordingSearchConn()
        tools = self._tools_with_conn(conn)
        res = tools.call('search', {'query': 'lloyds', 'method': 'fts', 'lexical_method': 'fts'})
        self.assertTrue(res['ok'], res)
        self.assertEqual(res['data']['method'], 'fts')
        self.assertEqual(res['data']['ranking'], 'postgresql_fts_ts_rank_cd')

    def test_vector_or_hybrid_on_discovery_scope_rejected_not_silently_downgraded(self):
        conn = RecordingSearchConn()
        tools = self._tools_with_conn(conn)
        for method in ('vector', 'hybrid'):
            with self.subTest(method=method):
                res = tools.call('search', {'query': 'python', 'method': method, 'scope': 'discovery'})
                self.assertFalse(res['ok'])
                self.assertEqual(res['error']['code'], 'invalid_arguments')
                self.assertIn('discovery', res['error'].get('hint', ''))
        self.assertEqual(conn.queries, [])

    def test_bm25_disabled_returns_safe_hint(self):
        tools = ReadTools()
        for args in ({'query': 'x', 'method': 'bm25'}, {'query': 'x', 'lexical_method': 'bm25'}):
            res = tools.call('search', args)
            self.assertFalse(res['ok'])
            self.assertEqual(res['error']['code'], 'invalid_arguments')
            self.assertIn('bm25_prefiltered', res['error'].get('hint', ''))

    def test_bm25_prefiltered_uses_lock_and_memory_trim_while_fts_does_not(self):
        conn = RecordingSearchConn()
        tools = self._tools_with_conn(conn)
        with patch.object(tools, '_release_retained_memory') as trim:
            tools.call('search', {'query': 'lloyds', 'method': 'fts_symbol'})
            trim.assert_not_called()
            tools.call('search', {'query': 'lloyds', 'method': 'bm25_prefiltered'})
            trim.assert_called_once()

    def test_discovery_history_supports_fts_fts_symbol_and_prefiltered_bm25(self):
        for method, expected_ranking in (
            ('fts', 'postgresql_fts_ts_rank_cd'),
            ('fts_symbol', 'postgresql_fts_symbol_ts_rank_cd'),
            ('bm25_prefiltered', 'postgresql_gin_prefiltered_bm25'),
        ):
            with self.subTest(method=method):
                conn = RecordingSearchConn()
                tools = self._tools_with_conn(conn)
                res = tools.call('search', {'query': 'Lloyds C++', 'method': method, 'scope': 'discovery', 'history': True})
                self.assertTrue(res['ok'], res)
                data = res['data']
                self.assertEqual(data['method'], method)
                self.assertEqual(data['ranking'], expected_ranking)
                self.assertTrue(data['history_included'])
                self.assertEqual(len(data['items']), 1)
                snap_sql, snap_params = next((s, p) for s, p in conn.queries if 'FROM jobwatch.discovery_candidate_snapshots' in s)
                self.assertIn('LIMIT %s', snap_sql)
                if method == 'bm25_prefiltered':
                    self.assertIn("to_tsquery('simple'", snap_sql)
                    self.assertEqual(snap_params[0], 'lloyds | sym_cpp')
                    self.assertIn('prefilter_limit', data)
                    self.assertEqual(data['candidate_pool_size'], 1)

    def test_agent_evidence_checks_readability_once_and_matches_method(self):
        conn = RecordingSearchConn()
        res = research._fetch_agent_evidence(conn, 'lloyds graduate', method='fts', limit=5)
        self.assertEqual(res['ranking'], 'postgresql_fts_ts_rank_cd')
        regclass_calls = [s for s, _ in conn.queries if 'to_regclass' in s]
        self.assertEqual(len(regclass_calls), 1)
        obs_sql = next(s for s, _ in conn.queries if 'FROM jobwatch.research_agent_evidence' in s)
        self.assertIn("websearch_to_tsquery('english'", obs_sql)

        conn2 = RecordingSearchConn()
        res2 = research._fetch_agent_evidence(conn2, '???', method='bm25_prefiltered', limit=5)
        self.assertEqual(res2['rows'], [])
        self.assertFalse(any('FROM jobwatch.research_agent_evidence' in s for s, _ in conn2.queries))

    def test_evidence_strips_internal_tsvectors_and_maps_missing_to_not_found(self):
        class EvConn:
            def __init__(self, row):
                self._row = row

            def execute(self, sql, params=None):
                if 'FROM jobwatch.posting_versions v' in sql:
                    return FakeResult([dict(self._row)] if self._row else [])
                if 'SELECT evidence FROM' in sql:
                    return FakeResult([{'evidence': b'{"title":"Grad"}'}])
                if 'FROM jobwatch.posting_events' in sql:
                    return FakeResult([])
                raise AssertionError(sql)

        row = {
            'id': uuid4(), 'posting_key': 'gh:co:1', 'origin': 'collector',
            'evidence': b'{"title":"Grad"}', 'search_tsv': "'grad':1", 'search_sym_tsv': "'grad':1",
            'is_current': True,
        }
        tools = self._tools_with_conn(EvConn(row))
        ok = tools.call('inspect_evidence', {'posting_key': 'gh:co:1'})
        self.assertTrue(ok['ok'], ok)
        self.assertNotIn('search_tsv', ok['data'])
        self.assertNotIn('search_sym_tsv', ok['data'])

        missing_tools = self._tools_with_conn(EvConn(None))
        missing = missing_tools.call('inspect_evidence', {'posting_key': 'gh:co:missing'})
        self.assertFalse(missing['ok'])
        self.assertEqual(missing['error']['code'], 'not_found')

    def test_sql_schema_strips_jobwatch_prefix_and_rejects_empty_after_prefix(self):
        seen_params = []

        class SchemaConn:
            def execute(self, sql, params=None):
                seen_params.append(params)
                return FakeResult([])

        tools = self._tools_with_conn(SchemaConn())
        ok = tools.call('sql_schema', {'table': 'jobwatch.postings'})
        self.assertTrue(ok['ok'], ok)
        self.assertEqual(seen_params[0], ('postings', 'postings'))
        bad = tools.call('sql_schema', {'table': 'jobwatch.'})
        self.assertFalse(bad['ok'])
        self.assertEqual(bad['error']['code'], 'invalid_arguments')

    def test_run_report_calendar_selection_rejects_since(self):
        tools = ReadTools()
        res = tools.call('run_report', {'kind': 'calendar_selection', 'since': '2026-01-01T00:00:00Z'})
        self.assertFalse(res['ok'])
        self.assertEqual(res['error']['code'], 'invalid_arguments')


class ToolErrorClassificationTests(unittest.TestCase):
    def test_owner_and_evidence_tools_classify_idle_timeout_and_connection_states(self):
        class SqlStateErr(Exception):
            def __init__(self, state):
                self.sqlstate = state

        ev = EvidenceTools()
        for state, expected in (('25P03', 'timeout'), ('57014', 'timeout'), ('57P01', 'connection_failed'), ('08006', 'connection_failed')):
            ev.submit_public_observation = lambda _s=state, **_: (_ for _ in ()).throw(SqlStateErr(_s))
            res = ev.call('submit_public_observation', {})
            self.assertEqual(res['error']['code'], expected)
            self.assertEqual(res['error']['sqlstate'], state)

        own = OwnerTools()
        own.prepare = lambda **_: (_ for _ in ()).throw(SqlStateErr('25P03'))
        self.assertEqual(own.call('prepare_owner_change', {'recipe': 'set_triage', 'values': {}})['error']['code'], 'timeout')


class PlainAndTokenFastPathTests(unittest.TestCase):
    def test_plain_and_tokens_preserve_exact_semantics(self):
        samples = [
            '',
            'Plain graduate C++20 and C#/.NET software engineer in London',
            '<p>Apply by <strong>29<sup>th</sup> November</strong> &amp;nbsp; 2026.</p>',
            '<script>var secret = "ignore";</script><style>.x{}</style><div>Python &lt;em&gt;Backend&lt;/em&gt;</div>',
            'Zero\u200bwidth\xa0space   tabs\tand\nnewlines',
        ]
        for s in samples:
            self.assertEqual(tokens(s), tokens(filtering.plain(s)), s)
        self.assertEqual(filtering.plain('<p><strong>29<sup>th</sup></strong></p>'), '29th')
        self.assertNotIn('ignore', filtering.plain('<script>ignore</script><p>visible</p>'))


@unittest.skipUnless(MCP, 'Install optional .[chat-mcp] for MCP schema and forwarding tests')
class McpServerSchemaAndForwardingTests(unittest.TestCase):
    def test_all_three_mcp_servers_enforce_strict_schemas_enums_and_descriptions(self):
        from jobwatch.postgres import evidence_mcp, owner_mcp, read_mcp

        async def check():
            servers = [
                ('read', read_mcp.server(shared=True)),
                ('owner', owner_mcp.server()),
                ('evidence', evidence_mcp.server()),
            ]
            for name, srv in servers:
                tools = await srv.list_tools()
                self.assertTrue(tools, name)
                for t in tools:
                    schema = t.inputSchema
                    self.assertIs(schema.get('additionalProperties'), False, f'{name}.{t.name}')
                    for param, pschema in schema['properties'].items():
                        self.assertTrue(pschema.get('description'), f'{name}.{t.name}.{param} missing description')

            read_srv = read_mcp.server(shared=True)
            self.assertIn('bm25_prefiltered', read_srv.instructions)
            self.assertIn('bm25 is disabled', read_srv.instructions)
            self.assertIn('Shared read-only scope', read_srv.instructions)
            read_tools = {t.name: t for t in await read_srv.list_tools()}
            search_props = read_tools['search'].inputSchema['properties']
            self.assertIsNone(search_props['method']['default'])
            self.assertIsNone(search_props['lexical_method']['default'])
            self.assertEqual(search_props['scope']['enum'], ['postings', 'discovery', 'all'])
            self.assertEqual(search_props['limit']['minimum'], 1)
            self.assertEqual(search_props['limit']['maximum'], 200)
            self.assertEqual(read_tools['run_report'].inputSchema['properties']['kind']['enum'],
                             ['daily', 'weekly', 'requirements', 'calendar', 'calendar_selection'])

        asyncio.run(check())

    def test_read_mcp_forwards_lexical_method_without_clobbering_method_and_rejects_extras(self):
        from jobwatch.postgres import read_mcp

        conn = RecordingSearchConn()
        core = ReadTools()

        @contextmanager
        def fake_session():
            yield conn

        core.session = fake_session
        srv = read_mcp.server(core, shared=True, query_inference='disabled')

        async def exercise():
            # Reported bug: lexical_method='fts_symbol' without method must actually run fts_symbol.
            res = await srv.call_tool('search', {'query': 'lloyds graduate', 'lexical_method': 'fts_symbol', 'scope': 'all'})
            payload = json.loads(res.content[0].text) if hasattr(res, 'content') else res[1]
            self.assertTrue(payload['ok'], payload)
            self.assertEqual(payload['data']['method'], 'fts_symbol')
            self.assertEqual(payload['data']['ranking'], 'postgresql_fts_symbol_ts_rank_cd')

            # Default search (both omitted) uses bm25_prefiltered.
            res_def = await srv.call_tool('search', {'query': 'lloyds graduate'})
            payload_def = json.loads(res_def.content[0].text) if hasattr(res_def, 'content') else res_def[1]
            self.assertTrue(payload_def['ok'], payload_def)
            self.assertEqual(payload_def['data']['method'], 'bm25_prefiltered')

            # Vector on disabled server still returns structured query_inference_disabled.
            res_vec = await srv.call_tool('search', {'query': 'lloyds', 'method': 'vector'})
            payload_vec = json.loads(res_vec.content[0].text) if hasattr(res_vec, 'content') else res_vec[1]
            self.assertFalse(payload_vec['ok'])
            self.assertEqual(payload_vec['error']['code'], 'query_inference_disabled')

            # Conflicting method + lexical_method returns structured invalid_arguments.
            res_conf = await srv.call_tool('search', {'query': 'lloyds', 'method': 'bm25_prefiltered', 'lexical_method': 'fts_symbol'})
            payload_conf = json.loads(res_conf.content[0].text) if hasattr(res_conf, 'content') else res_conf[1]
            self.assertFalse(payload_conf['ok'])
            self.assertEqual(payload_conf['error']['code'], 'invalid_arguments')

            # Unknown/misspelled parameter is rejected instead of silently dropped.
            with self.assertRaises(Exception):
                await srv.call_tool('search', {'query': 'lloyds', 'search_scope': 'all'})

            # Disabled method='bm25' is rejected by schema enum.
            with self.assertRaises(Exception):
                await srv.call_tool('search', {'query': 'lloyds', 'method': 'bm25'})

        asyncio.run(exercise())

    def test_evidence_and_owner_mcp_reject_extra_args_and_evidence_accepts_null_optional_strings(self):
        from jobwatch.postgres import evidence_mcp, owner_mcp

        captured = []

        class StubCore:
            def call(self, tool, args):
                captured.append((tool, args))
                return {'schema': 'jobwatch.evidence/1', 'ok': True, 'data': {'recorded': True}}

        ev_srv = evidence_mcp.server(StubCore())
        own_srv = owner_mcp.server(StubCore())

        async def exercise():
            await ev_srv.call_tool('submit_public_observation', {
                'kind': 'deadline_wording',
                'logical_contributor': 'chatgpt-research',
                'source_url': 'https://example.com/jobs/1',
                'claim_summary': 'Deadline observed',
                'claimed_actor': None,
                'observed_wording': None,
            })
            self.assertEqual(captured[-1][1]['claimed_actor'], '')
            self.assertEqual(captured[-1][1]['observed_wording'], '')

            await ev_srv.call_tool('submit_public_vacancy', {
                'logical_contributor': 'chatgpt-research',
                'company': 'Acme',
                'title': 'Graduate SWE',
                'posting_url': 'https://example.com/jobs/2',
                'claimed_actor': None,
                'location_text': None,
                'country': None,
                'description_excerpt': None,
            })
            self.assertEqual(captured[-1][1]['location_text'], '')

            with self.assertRaises(Exception):
                await ev_srv.call_tool('submit_public_observation', {
                    'kind': 'deadline_wording',
                    'logical_contributor': 'chatgpt-research',
                    'source_url': 'https://example.com/jobs/1',
                    'claim_summary': 'Deadline observed',
                    'bogus': 1,
                })

            with self.assertRaises(Exception):
                await own_srv.call_tool('prepare_owner_change', {
                    'recipe': 'set_triage',
                    'values': {'posting_key': 'x', 'decision': 'interested'},
                    'bogus': 1,
                })

        asyncio.run(exercise())


if __name__ == '__main__':
    unittest.main()
