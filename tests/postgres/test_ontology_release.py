"""One monitored source, synthetic HTTP, real receipt and analysis tables and Research SQL."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from jobwatch.postgres.orchestrator import collect_monitored
from jobwatch.postgres.publisher import Collector
from jobwatch.postgres.read_tools import ReadTools
from support import DatabaseTest, actor
from test_publisher import raw
from test_discovery_m0_m1_pg import page, sitemap

AVAILABLE = all(importlib.util.find_spec(name) for name in ('hamilton', 'cassis', 'bs4', 'yaml', 'httpx'))
if AVAILABLE:
    import httpx
    from jobwatch.analysis.incremental import process_conditions
    from jobwatch.analysis.postgres import analyse_retained_version

ROOT = Path(__file__).resolve().parents[2]
GRANT = ROOT / 'docs/ontology/releases/v0.1/grant.sql'
SPONSORSHIP = GRANT.with_name('grant-sponsorship.sql')


@unittest.skipUnless(AVAILABLE, 'Install .[analysis,acquisition]')
class OntologyReleaseTests(DatabaseTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with cls.target.connect('postgres') as conn:
            if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname='jobwatch_agent_readonly'").fetchone():
                roles = (ROOT / 'sql/postgresql/agent_roles.sql').read_text()
                conn.execute(roles.replace('\\set ON_ERROR_STOP on', '').replace(':"DBNAME"', 'jobwatch_foundation_test'))

    def setUp(self):
        super().setUp()
        with self.target.connect('jobwatch_owner') as conn, conn.transaction():
            actor(conn)
            conn.execute("""UPDATE jobwatch.sources SET status='monitored',
                validation_url='https://example.org', endpoint_checked_at=now(),
                mapping_verified_at=now(), mapping_verified_by='test', mapping_evidence='official page'
                WHERE id=%s""", (self.source,))
        self.collector = Collector(self.target.config('jobwatch_collector'), actor='collector:ontology-test')

    def capture(self, jobs, *, status=200):
        payload = b'' if status == 304 else json.dumps({'jobs': jobs, 'meta': {'total': len(jobs)}}).encode()

        def dispatch(request):
            self.assertEqual(request.url.host, 'boards-api.greenhouse.io')
            return httpx.Response(status, stream=httpx.ByteStream(payload),
                                  headers={'content-type': 'application/json', 'etag': '"stable"'})

        result = collect_monitored(self.collector, capture_greenhouse=self.source,
                                   capture_transport=httpx.MockTransport(dispatch))
        self.assertEqual(result['request_attempts'], 1)
        self.assertEqual(result['sources'][0]['captured_bytes'], len(payload))
        return result

    def batch(self, limit=20):
        return process_conditions(self.collector, self.source, limit=limit)

    def test_new_changed_and_unchanged_with_screening_and_history(self):
        first = raw(description='We cannot sponsor visas for this role.')
        other = raw('2', description='You must have the right to work in the UK.')
        excluded = raw('3', title='Senior Software Engineer', description='We cannot sponsor visas.')
        self.assertEqual(self.capture([first, other, excluded])['exit_code'], 0)
        self.assertEqual(self.batch(1)['remaining'], 1)
        self.assertEqual(self.batch()['processed'], 1)
        self.assertEqual(self.capture([first, other, excluded], status=304)['exit_code'], 0)
        self.assertEqual(self.batch()['selected'], 0)
        changed = raw(description='We cannot sponsor visas for this role unless you already work here.')
        self.capture([changed, other, excluded])
        self.assertEqual(self.batch()['processed'], 1)
        self.assertEqual(self.batch()['selected'], 0)
        with self.target.connect('jobwatch_owner') as conn:
            rows = conn.execute("""SELECT kind, value, is_current_version, condition_text
                FROM jobwatch.research_condition_claims ORDER BY kind, is_current_version""").fetchall()
            self.assertEqual([(r['kind'], r['value'], r['is_current_version']) for r in rows],
                             [('sponsorship', 'unavailable', False), ('sponsorship', 'conditional', True),
                              ('work_authorisation', 'required', True)])
            self.assertEqual(rows[1]['condition_text'], 'unless you already work here')
        self.assertEqual(self.scalar("""SELECT count(*) FROM jobwatch.research_condition_analysis c
            JOIN jobwatch.analysis_artifacts a ON a.artifact_id = c.artifact_id
            JOIN jobwatch.analysis_artifacts p ON p.artifact_id = a.input_manifest->'projection'->>'artifact'
            JOIN jobwatch.captured_representations r
              ON r.captured_representation_id = p.input_manifest->'source_document'->>'capture'
            WHERE p.input_manifest->'source_document'->>'member_path' LIKE '/jobs/%'"""), 3)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.acquisition_runs'), 3)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.qualification_claims"), 0)

    def test_uncaptured_and_failed_versions_do_not_become_claims(self):
        self.assertEqual(self.capture([], status=503)['exit_code'], 2)
        self.assertEqual(self.batch()['selected'], 0)
        self.collector.collect_source(self.source, get_json=lambda _: {'jobs': [raw()], 'meta': {'total': 1}})
        self.assertEqual(self.batch()['selected'], 0)
        version = self.scalar('SELECT current_version_id FROM jobwatch.postings')
        analyse_retained_version(self.collector, version, outputs=('conditions',))
        self.capture([raw()])
        self.assertEqual(self.batch()['processed'], 1)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.research_condition_analysis'), 2)
        self.assertEqual(self.batch()['remaining'], 0)

    def test_retry_and_fail_closed_source_selection(self):
        with self.assertRaises(ValueError):
            collect_monitored(self.collector, capture_greenhouse=self.source + 1)
        with self.assertRaises(ValueError):
            collect_monitored(self.collector, capture_greenhouse=self.source, get_json=lambda _: {})
        with self.assertRaises(ValueError):
            self.batch(101)
        self.capture([raw(), raw('2')])
        with patch('jobwatch.analysis.incremental.analyse_version', side_effect=ValueError('private')):
            self.assertEqual(self.batch(1)['failed'], 1)
        self.assertEqual(self.batch()['processed'], 2)
        self.assertEqual(self.batch()['remaining'], 0)

    def grant_trial(self, *, sponsorship=True):
        with self.target.connect() as conn:
            conn.execute(GRANT.read_text())
            if sponsorship:
                conn.execute(SPONSORSHIP.read_text())

        def revoke():
            with self.target.connect() as conn:
                conn.execute('REVOKE SELECT ON jobwatch.research_condition_analysis FROM jobwatch_agent_readonly')
                conn.execute("""DROP VIEW jobwatch.research_condition_lineage, jobwatch.research_pilot_claims,
                    jobwatch.research_pilot_support, jobwatch.research_pilot_state, jobwatch.research_pilot_kinds""")

        self.addCleanup(revoke)

    def test_retained_workday_sponsorship_is_not_an_http_receipt(self):
        base = 'https://acme.wd3.myworkdayjobs.com/Graduate_careers'
        with self.target.connect('jobwatch_owner') as conn, conn.transaction():
            actor(conn)
            sid = conn.execute("""INSERT INTO jobwatch.sources
                (provider, board, region, employer_id, status, validation_url, endpoint_checked_at,
                 mapping_verified_at, mapping_verified_by, mapping_evidence)
                VALUES ('workday', %s, 'global', %s, 'monitored', %s, now(), now(), 'test', 'official page')
                RETURNING id""", ('acme.wd3.Graduate_careers', self.employer, base)).fetchone()['id']
        url = base + '/job/Manchester/Graduate_163389'
        advert = page('Graduate Software Engineer', '163389').replace(
            'Graduate Software Engineer description.', 'We cannot sponsor visas for this role.')
        pages = {base + '/siteMap.xml': sitemap(url), url: advert}
        _, status = self.collector.collect_source(sid, get_text=lambda url, **kw: pages[url])
        self.assertEqual(status, 'published')
        with self.assertRaises(ValueError):
            process_conditions(self.collector, sid, limit=1)
        result = process_conditions(self.collector, sid, limit=1, retained_workday=True)
        self.assertEqual((result['basis'], result['processed']), ('retained_record_only', 1))
        self.assertEqual(process_conditions(self.collector, sid, limit=1, retained_workday=True)['selected'], 0)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.acquisition_runs'), 0)
        self.grant_trial()
        with self.target.connect() as conn:
            row = conn.execute("""SELECT c.value, l.evidence_basis, l.capture_id, l.member_path, s.field_path
                FROM jobwatch.research_condition_claims c
                JOIN jobwatch.research_condition_lineage l USING (artifact_id, version_id)
                JOIN jobwatch.research_condition_support s USING (assertion_id, version_id)
                WHERE c.kind='sponsorship' AND s.exact_quote=c.wording""").fetchone()
        self.assertEqual(tuple(row.values()),
                         ('unavailable', 'retained_record_only', None, None, '/json_ld/description'))

    def test_research_grant_is_separate_and_narrow(self):
        self.capture([raw(description='We cannot sponsor visas for this role.')])
        self.batch()
        with self.target.connect() as conn:
            conn.execute('GRANT USAGE ON SCHEMA jobwatch TO jobwatch_agent_readonly')
        read = ReadTools(self.target.config('jobwatch_agent_readonly'), shared=True)
        query = """SELECT c.value, s.exact_quote, s.field_path, s.retained_digest, l.evidence_basis, l.member_path
            FROM jobwatch.research_pilot_claims c
            JOIN jobwatch.research_pilot_support s USING (assertion_id, version_id)
            JOIN jobwatch.research_condition_lineage l USING (artifact_id, version_id)
            WHERE c.is_current_version AND c.is_latest_interpretation AND c.posting_status='listed'
              AND c.kind='sponsorship' AND s.exact_quote=c.wording"""
        args = {'sql': query, 'limit': 5}
        self.assertFalse(read.call('sql_query', args)['ok'])
        self.grant_trial()
        response = read.call('sql_query', args)
        self.assertTrue(response['ok'], response)
        self.assertEqual(response['data']['rows'][0][:3],
                         ['unavailable', 'We cannot sponsor visas for this role.', '/content'])
        self.assertEqual(response['data']['rows'][0][4:], ['qualified_capture_member', '/jobs/0'])
        for sql in ('SELECT * FROM jobwatch.research_condition_claims', 'SELECT * FROM jobwatch.research_condition_support',
                    'SELECT * FROM jobwatch.research_condition_state', 'SELECT * FROM jobwatch.payloads', 'SELECT * FROM jobwatch.owner_audit',
                    'DELETE FROM jobwatch.condition_claims'):
            self.assertFalse(read.call('sql_query', {'sql': sql, 'limit': 5})['ok'])
        self.assertFalse(self.scalar("""SELECT has_table_privilege(
            'jobwatch_agent_owner','jobwatch.research_condition_claims','SELECT')"""))

    def test_pilot_views_withhold_unqualified_kinds_without_implying_silence(self):
        self.capture([raw(description='We cannot sponsor visas for this role. You must be a British citizen. '
                                      'You must hold active SC clearance.')])
        self.batch()
        self.grant_trial()
        with self.target.connect() as conn:
            stored = conn.execute('SELECT DISTINCT kind FROM jobwatch.research_condition_claims').fetchall()
            self.assertTrue({'citizenship', 'clearance'} & {r['kind'] for r in stored}, stored)
            shown = conn.execute('SELECT kind, value, last_seen_at FROM jobwatch.research_pilot_claims').fetchall()
            self.assertEqual([(r['kind'], r['value']) for r in shown], [('sponsorship', 'unavailable')])
            self.assertIsNotNone(shown[0]['last_seen_at'])
            quotes = conn.execute('SELECT exact_quote FROM jobwatch.research_pilot_support').fetchall()
            sentence = 'We cannot sponsor visas for this role.'
            self.assertIn(sentence, [r['exact_quote'] for r in quotes])
            self.assertTrue(all(r['exact_quote'] in sentence for r in quotes), quotes)
            state = {r.pop('kind'): r for r in map(dict, conn.execute("""SELECT kind, state, stated_values,
                statements, open_mentions FROM jobwatch.research_pilot_state""").fetchall())}
        self.assertEqual(state['sponsorship']['stated_values'], ['unavailable'])
        self.assertEqual(state['work_authorisation']['state'], 'no_statement_found')
        for kind in ('citizenship', 'clearance'):
            self.assertEqual(state[kind], {'state': 'not_qualified', 'stated_values': None,
                                           'statements': None, 'open_mentions': None})

    def test_sponsorship_stays_withheld_until_its_separate_step(self):
        self.capture([raw(description='We cannot sponsor visas for this role.'),
                      raw('2', description='You must have the right to work in the UK.')])
        self.batch()
        self.grant_trial(sponsorship=False)

        def visible():
            with self.target.connect() as conn:
                claims = conn.execute('SELECT DISTINCT kind::text FROM jobwatch.research_pilot_claims ORDER BY 1').fetchall()
                states = conn.execute("""SELECT DISTINCT kind FROM jobwatch.research_pilot_state
                    WHERE state='not_qualified' ORDER BY 1""").fetchall()
                quotes = conn.execute('SELECT count(*) AS n FROM jobwatch.research_pilot_support').fetchone()['n']
            return [r['kind'] for r in claims], [r['kind'] for r in states], quotes

        kinds, withheld, quotes = visible()
        self.assertEqual((kinds, withheld), (['work_authorisation'], ['citizenship', 'clearance', 'sponsorship']))
        with self.target.connect() as conn:
            conn.execute(SPONSORSHIP.read_text())
        kinds, withheld, more = visible()
        self.assertEqual((kinds, withheld), (['sponsorship', 'work_authorisation'], ['citizenship', 'clearance']))
        self.assertGreater(more, quotes)
        with self.target.connect() as conn, self.assertRaises(Exception):
            conn.execute(SPONSORSHIP.read_text())
