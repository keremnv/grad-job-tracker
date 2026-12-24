"""Offline checks for the migration-bound backup compatibility contract."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from jobwatch.postgres import schema_contract
from jobwatch.postgres.git_snapshot import ImportProblem
from jobwatch.postgres.migrate import load_migrations

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'infra/aws/scripts'))
import database_backup as backup


class Catalog:
    def __init__(self, version, *, extra=None, corrupt=False, populated=()):
        self.ledger=[dict(version=m.version,filename=m.filename,sha256=m.checksum)
                     for m in load_migrations()[:version]]
        if corrupt:
            self.ledger[-1]['sha256']='invalid'
        self.names=set(schema_contract.expected_tables(version))
        if extra:
            self.names.add(extra)
        self.populated=set(populated)
    def execute(self, query, *args):
        if 'SELECT version,filename,sha256' in query:
            return self.ledger
        if 'SELECT c.relname' in query:
            return [dict(relname=t) for t in self.names]
        if query.startswith('SELECT EXISTS'):
            name=query.split('jobwatch.',1)[1].split(')',1)[0]
            class One:
                def fetchone(inner):
                    return {'present':name in self.populated}
            return One()
        raise AssertionError(query)


class InventoryTests(unittest.TestCase):
    def test_every_migration_prefix_is_explicit_and_current_is_required(self):
        newest=load_migrations()[-1].version
        for v in range(1,newest+1):
            with self.subTest(v=v):
                version,tables=schema_contract.approved_inventory(Catalog(v),allow_prefix=True)
                self.assertEqual(version,v)
                self.assertEqual(len(tables),len(set(tables)))
        with self.assertRaises(ImportProblem):
            schema_contract.approved_inventory(Catalog(newest-1))
        self.assertEqual(schema_contract.approved_inventory(Catalog(newest))[0],newest)

    def test_refuses_ledger_drift_and_unexpected_data_table(self):
        newest=load_migrations()[-1].version
        for catalog in (Catalog(newest,extra='unknown'),Catalog(newest,corrupt=True)):
            with self.assertRaises(ImportProblem):
                schema_contract.approved_inventory(catalog,allow_prefix=True)
        catalog=Catalog(newest)
        catalog.names.remove('payloads')
        with self.assertRaises(ImportProblem):
            schema_contract.approved_inventory(catalog)

    def test_old_algorithm_cannot_omit_nonempty_ontology(self):
        catalog=Catalog(load_migrations()[-1].version,populated=('payloads',))
        for mode in backup.LEGACY_MODES:
            with self.assertRaisesRegex(backup.BackupError,'Legacy fingerprint'):
                backup._fingerprint_tables(catalog,mode=mode,allow_prefix=True)

    def test_manifest_dispatch(self):
        for mode in (*backup.LEGACY_MODES,backup.FINGERPRINT_MODE):
            manifest={} if mode is None else {'fingerprint_mode':mode}
            with patch.object(backup,'fingerprint',return_value='proof') as fp:
                self.assertEqual(backup.fingerprint_for_manifest(None,manifest),'proof')
                fp.assert_called_once_with(None,mode=mode,allow_prefix=True)
        with self.assertRaisesRegex(backup.BackupError,'Unknown backup fingerprint'):
            backup.fingerprint_for_manifest(None,{'fingerprint_mode':'future'})
