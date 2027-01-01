"""Condition claims on the disposable harness. The condition views are installed by packaged migration 0024."""
import copy
import importlib.util
from pathlib import Path
import unittest

import psycopg

from support import DatabaseTest, Target, actor, run, version
from jobwatch.postgres.migrate import MigrationError, load_migrations, migrate
from jobwatch.postgres.publisher import Collector

AVAILABLE = all(importlib.util.find_spec(x) for x in ('hamilton', 'cassis', 'bs4', 'yaml'))
if AVAILABLE:
    from jobwatch.analysis.condition_mappings import MAPPING
    from jobwatch.analysis.postgres import analyse_retained_version

EDUCATION = (Path(__file__).parents[2] / 'sql/postgresql/proposals/education_research.sql').read_text()


@unittest.skipUnless(AVAILABLE, 'Install .[analysis]')
class ConditionClaimTests(DatabaseTest):
    def setUp(self):
        super().setUp()
        self.collector = Collector(self.target.config('jobwatch_collector'), actor='collector:condition-test')

    def analyse(self, vid, **kwargs):
        report = analyse_retained_version(self.collector, vid, outputs=('conditions',), **kwargs)
        self.assertEqual(report['failures'], {})
        return [e['node'] for e in report['executions'] if e['outcome'] == 'executed']

    def rows(self, sql, *params):
        with self.target.connect('jobwatch_owner') as conn:
            return conn.execute(sql, params).fetchall()

    def state(self, vid, kind='sponsorship'):
        row, = self.rows('SELECT * FROM jobwatch.research_condition_state WHERE version_id=%s AND kind=%s', vid, kind)
        return row['state'], row['stated_values']

    def test_claim_reaches_the_original_record(self):
        _, vid, _ = self.seed(evidence={'id': '1', 'content': '<h2>Visas</h2><p>We cannot sponsor visas for this role unless you already work here.</p>'})
        self.assertEqual(self.state(vid), ('not_analysed', None))
        self.assertEqual(self.analyse(vid), ['projection', 'condition_document', 'conditions'])
        claim, = self.rows('SELECT * FROM jobwatch.research_condition_claims')
        self.assertEqual((claim['kind'], claim['value'], claim['value_type'], claim['scope_text']), ('sponsorship', 'conditional', 'employer_provision', 'for this role'))
        self.assertEqual(claim['condition_text'], 'unless you already work here')
        self.assertTrue(claim['is_current_version'])
        digest = self.scalar('SELECT evidence_sha256 FROM jobwatch.posting_versions WHERE id=%s', (vid,))
        support = self.rows('SELECT * FROM jobwatch.research_condition_support WHERE assertion_id=%s', claim['assertion_id'])
        self.assertTrue(support and all(s['retained_digest'] == digest and s['field_path'] == '/content' for s in support))
        self.assertIn(claim['wording'], {s['exact_quote'] for s in support})
        self.assertEqual(self.analyse(vid), [])

    def test_three_ways_of_having_no_answer(self):
        _, silent, _ = self.seed(evidence={'id': '1', 'content': '<p>Based in London.</p>'})
        self.analyse(silent)
        self.assertEqual(self.state(silent), ('no_statement_found', None))
        with self.target.connect('jobwatch_collector') as conn, conn.transaction():
            actor(conn)
            source = conn.execute('SELECT source_id AS s, posting_key AS k FROM jobwatch.posting_versions').fetchone()
            asked = version(conn, source['k'], source['s'], run(conn, source['s'])['id'], evidence={'id': '1', 'content': '<p>Will you need visa sponsorship?</p>'})
        self.assertEqual(self.state(asked), ('not_analysed', None))
        self.analyse(asked)
        self.assertEqual(self.state(asked), ('mentioned_without_answer', None))

    def test_conflict_and_scoped_difference_are_told_apart(self):
        _, vid, _ = self.seed(evidence={'id': '1', 'content': '<p>We offer visa sponsorship.</p><p>Visa sponsorship is not available.</p>'
                                        '<p>UK roles: Active SC clearance is required for this role. Active SC clearance is desirable for all other roles.</p>'})
        self.analyse(vid)
        self.assertEqual(self.state(vid), ('conflicting', ['offered', 'unavailable']))
        self.assertEqual(self.state(vid, 'clearance'), ('differs_by_scope_or_condition', ['preferred', 'required']))

    def test_new_interpretation_keeps_the_old_one(self):
        _, vid, _ = self.seed(evidence={'id': '1', 'content': '<p>Active SC clearance is desirable.</p>'})
        self.analyse(vid)
        before = self.scalar('SELECT clock_timestamp()')
        changed = copy.deepcopy(MAPPING)
        changed['revision'] = 'test-map'
        changed['rules'] = [r for r in changed['rules'] if r['target'] != 'clearance']
        self.assertEqual(self.analyse(vid, condition_mapping=changed), ['conditions'])
        self.assertEqual(self.state(vid, 'clearance'), ('mentioned_without_answer', None))
        old, = self.rows('SELECT * FROM jobwatch.research_condition_claims')
        self.assertEqual((old['value'], old['is_latest_interpretation']), ('preferred', False))
        self.assertLess(old['executed_at'], before)
        maps = self.rows("""SELECT convert_from(p.stored_bytes,'UTF8')::jsonb->>'revision' AS r FROM jobwatch.research_condition_analysis a
            JOIN jobwatch.payloads p ON p.sha256=a.mapping_digest ORDER BY executed_at DESC""")
        self.assertEqual([m['r'] for m in maps], ['test-map', MAPPING['revision']])

    def test_database_refuses_meaningless_values(self):
        _, vid, _ = self.seed(evidence={'id': '1', 'content': '<p>We can sponsor visas.</p>'})
        self.analyse(vid)
        with self.target.connect() as conn:
            aid = conn.execute('SELECT assertion FROM jobwatch.condition_claims').fetchone()['assertion']
        insert = 'INSERT INTO jobwatch.condition_claims(condition_claim_id,assertion,kind,modality,availability,wording) VALUES (%s,%s,%s,%s,%s,%s)'
        for kind, modality, availability in (('sponsorship', 'required', None), ('clearance', None, 'offered'), ('clearance', None, None), ('sponsorship', 'required', 'offered')):
            with self.subTest(kind=kind, modality=modality, availability=availability):
                self.rejected(psycopg.errors.CheckViolation, insert, params=('x', aid, kind, modality, availability, 'w'))

    def test_education_and_read_scope(self):
        with self.target.connect() as conn, conn.transaction():
            conn.execute(EDUCATION)
        _, vid, _ = self.seed(evidence={'id': '1', 'content': '<p>You must have a degree with at least a 2:1.</p>'})
        report = analyse_retained_version(self.collector, vid, outputs=('education',))
        self.assertFalse(report['failures'])
        claim, = self.rows('SELECT * FROM jobwatch.research_education_claims')
        self.assertEqual((claim['degree_level'], claim['classification_code']), ('degree','UK_2_1'))
        self.assertTrue(self.rows('SELECT * FROM jobwatch.research_education_support'))
        self.assertEqual(self.state(vid), ('not_analysed', None))
        with self.target.connect() as conn:
            self.assertFalse(conn.execute("SELECT has_table_privilege('jobwatch_owner','jobwatch.qualification_claims','INSERT') AS ok").fetchone()['ok'])

    def test_agents_and_owner_cannot_write(self):
        self.rejected(psycopg.errors.InsufficientPrivilege, "INSERT INTO jobwatch.condition_claims(condition_claim_id,assertion,kind,availability,wording) VALUES ('x','x','sponsorship','offered','w')", user='jobwatch_owner')
        self.rejected(psycopg.errors.InsufficientPrivilege, 'DELETE FROM jobwatch.condition_claims', user='jobwatch_collector')
        for role in ('jobwatch_chat_readonly', 'jobwatch_agent_readonly'):
            if self.scalar('SELECT count(*) FROM pg_roles WHERE rolname=%s', (role,)):
                self.assertFalse(self.scalar("SELECT has_table_privilege(%s,'jobwatch.research_condition_claims','SELECT')", (role,)))


class ConditionUpgradeTests(unittest.TestCase):
    def test_existing_sponsorship_is_not_silently_reinterpreted(self):
        target = Target.verified()
        target.reset_schema()
        plan = load_migrations()
        with target.connect() as conn:
            migrate(conn, plan[:23])
            conn.execute("""SET LOCAL jobwatch.actor='fixture:upgrade';
                INSERT INTO jobwatch.transformations VALUES ('t','fixture','1');
                INSERT INTO jobwatch.transformation_executions VALUES ('e','t',clock_timestamp());
                INSERT INTO jobwatch.employers(slug,name) VALUES ('fixture','Fixture');
                INSERT INTO jobwatch.assertions(assertion_id,basis,produced_by,recorded_at,record_order,about_employer)
                SELECT 'a','system_interpretation','e',clock_timestamp(),1,id FROM jobwatch.employers;
                INSERT INTO jobwatch.condition_claims VALUES ('c','a','sponsorship','required','Original wording')""")
            with self.assertRaisesRegex(MigrationError, '23514'):
                migrate(conn, plan)
            self.assertEqual(conn.execute('SELECT max(version) AS v FROM jobwatch.schema_migrations').fetchone()['v'], 23)
            self.assertIsNone(conn.execute("SELECT to_regclass('jobwatch.research_condition_state') AS view").fetchone()['view'])
            self.assertEqual(conn.execute("SELECT modality FROM jobwatch.condition_claims").fetchone()['modality'], 'required')
            conn.execute("UPDATE jobwatch.condition_claims SET kind='clearance'")
            self.assertEqual(migrate(conn, plan), [m.filename for m in plan[23:]])
            self.assertEqual(migrate(conn, plan), [])
            row = conn.execute("SELECT modality, availability, wording FROM jobwatch.condition_claims").fetchone()
            self.assertEqual(tuple(row.values()), ('required', None, 'Original wording'))


if __name__ == '__main__':
    unittest.main()
