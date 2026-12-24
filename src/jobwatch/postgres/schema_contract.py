"""Versioned physical table inventory for migration, import and backup checks.

An approved prefix permits recovery of an earlier dump without migrating it.
New backups and the legacy importer require the exact packaged ledger.
"""
from .git_snapshot import ImportProblem
from .import_plan import TABLES
from .migrate import load_migrations
from .ontology_schema import (ONTOLOGY_TABLES, ANALYSIS_TABLES, RESOLUTION_TABLES,
                              REGISTRATION_TABLES, SOURCE_REGISTRATION_TABLES)

# Each persistent table must be accounted for. Views, indexes and sequences
# are checked separately by the schema snapshot and backup sequence receipt.
ADDITIONS = {
    1: (*TABLES, 'owner_audit', 'schema_migrations'),
    4: ('embedding_chunks',),
    7: ('calendar_selections',),
    8: ('discovery_candidates',),
    10: ('discovered_boards',),
    11: ('discovery_candidate_snapshots',),
    12: ('agent_evidence_budgets','agent_evidence_observations','agent_evidence_corroborations'),
    16: ONTOLOGY_TABLES,
    18: ANALYSIS_TABLES,
    19: RESOLUTION_TABLES,
    21: REGISTRATION_TABLES,
    22: SOURCE_REGISTRATION_TABLES,
}


def expected_tables(version):
    return tuple(table for added, tables in ADDITIONS.items() if added <= version for table in tables)


def approved_inventory(conn, *, allow_prefix=False):
    expected = [(m.version,m.filename,m.checksum) for m in load_migrations()]
    actual = [(r['version'],r['filename'],r['sha256']) for r in conn.execute(
        'SELECT version,filename,sha256 FROM jobwatch.schema_migrations ORDER BY version')]
    if not actual or actual != (expected[:len(actual)] if allow_prefix else expected):
        raise ImportProblem('Database migration ledger does not match approved packaged migrations')
    names = expected_tables(actual[-1][0])
    tables = {r['relname'] for r in conn.execute(
        """SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname='jobwatch' AND c.relkind IN ('r','p')""")}
    if tables != set(names):
        raise ImportProblem('Unexpected or missing tables in jobwatch schema; refusing verification')
    return actual[-1][0], names
