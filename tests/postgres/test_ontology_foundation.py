"""M1 migration rehearsal on the existing verified, disposable PG17 harness."""
from pathlib import Path
import unittest
from unittest.mock import patch

from jobwatch.postgres.migrate import load_migrations, migrate
from jobwatch.postgres.importer import check_migrations
from jobwatch.postgres.git_snapshot import ImportProblem
from support import ENABLED, ONTOLOGY_TABLES, Target

M1 = Path(__file__).resolve().parents[2] / 'docs/ontology/m1'


@unittest.skipUnless(ENABLED, 'Run scripts/test_postgres.sh for disposable PostgreSQL integration tests')
class OntologyFoundationTests(unittest.TestCase):
    def test_v15_upgrade_and_physical_contract(self):
        target = Target.verified()
        target.reset_schema()
        with target.connect() as conn:
            plan = load_migrations()
            self.assertEqual(plan[15].filename, '0016_ontology_foundation.sql')
            migrate(conn, plan[:15])
            conn.execute((M1 / 'legacy_fixture.sql').read_text(), prepare=False)
            tables = [r['tablename'] for r in conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='jobwatch' AND tablename<>'schema_migrations' ORDER BY 1")]
            views = [r['viewname'] for r in conn.execute(
                "SELECT viewname FROM pg_views WHERE schemaname='jobwatch' ORDER BY 1")]

            def snapshot():
                from psycopg import sql
                rows = {}
                for table in tables:
                    rows[table] = conn.execute(sql.SQL(
                        "SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY to_jsonb(x)::text),'[]') AS rows FROM {} x"
                    ).format(sql.Identifier('jobwatch', table))).fetchone()['rows']
                acl = conn.execute("""
                    SELECT c.relname,c.relacl::text,a.attname,a.attacl::text
                    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                    JOIN pg_attribute a ON a.attrelid=c.oid
                    WHERE n.nspname='jobwatch' AND c.relname=ANY(%s) AND a.attnum>0 AND NOT a.attisdropped
                    ORDER BY c.relname,a.attnum
                    """, (tables + views,)).fetchall()
                defs = [conn.execute("SELECT pg_get_viewdef(%s::regclass,true) AS definition",
                    ('jobwatch.' + view,)).fetchone()['definition'] for view in views]
                return rows, acl, defs

            before = snapshot()
            self.assertEqual(migrate(conn, plan[:16]), [plan[15].filename])
            self.assertEqual(migrate(conn, plan[:16]), [])
            self.assertEqual(snapshot(), before)
            new = {r['tablename'] for r in conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='jobwatch'")} - set(tables) - {'schema_migrations'}
            self.assertEqual(new, set(ONTOLOGY_TABLES))
            for tablename in ONTOLOGY_TABLES:
                from psycopg import sql
                self.assertEqual(conn.execute(sql.SQL("SELECT count(*) AS n FROM {}").format(
                    sql.Identifier('jobwatch', tablename))).fetchone()['n'], 0)
            leaks = conn.execute("""
                SELECT c.relname,r.rolname,p.priv FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                CROSS JOIN pg_roles r
                CROSS JOIN (VALUES ('INSERT'),('UPDATE'),('DELETE'),('TRUNCATE'),('SELECT')) p(priv)
                WHERE n.nspname='jobwatch' AND c.relname=ANY(%s)
                AND r.rolname IN ('jobwatch_owner','jobwatch_collector','jobwatch_chat_readonly','jobwatch_embedding_writer',
                    'jobwatch_agent_owner','jobwatch_agent_readonly','jobwatch_calendar_reader','jobwatch_agent_evidence')
                AND (p.priv<>'SELECT' OR r.rolname NOT IN ('jobwatch_owner','jobwatch_collector'))
                AND has_table_privilege(r.oid,c.oid,p.priv)
                """, (list(ONTOLOGY_TABLES),)).fetchall()
            self.assertEqual(leaks, [])
            # This rehearsal deliberately uses the M1 prefix, not later writers.
            with patch("jobwatch.postgres.schema_contract.load_migrations", return_value=plan[:16]):
                check_migrations(conn)
            findings = (M1 / 'findings.sql').read_text().split(';', 1)[1]
            with conn.transaction():
                conn.execute("SET LOCAL search_path=jobwatch,pg_catalog")
                conn.execute((M1 / 'fixture.sql').read_text(), prepare=False)
                self.assertEqual(conn.execute(findings).fetchall(), [])
                with patch("jobwatch.postgres.schema_contract.load_migrations", return_value=plan[:16]):
                    with self.assertRaisesRegex(ImportProblem, 'Ontology records exist'):
                        check_migrations(conn)
                conn.execute((M1 / 'rejects.sql').read_text(), prepare=False)
                conn.execute((M1 / 'faults.sql').read_text(), prepare=False)
                detected = {(r['code'],r['id']) for r in conn.execute(findings)}
                self.assertEqual(detected, {
                    ('unsupported_assertion','grade'), ('multiple_details','announce'),
                    ('retained_document_digest_mismatch','dlegacy'),
                    ('run_receipt_mismatch','00000000-0000-4000-8000-000000000003'),
                    ('absence_receipt_mismatch','a6'), ('revalidation_reference_mismatch','f4'),
                })
