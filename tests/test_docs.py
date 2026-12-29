import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('docs_check', ROOT / 'scripts/docs_check.py')
docs_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(docs_check)


class DocumentationTests(unittest.TestCase):
    def test_links_and_index_are_complete(self):
        self.assertEqual(docs_check.problems(), [])

    def test_broken_link_and_unlisted_document_are_reported(self):
        with tempfile.TemporaryDirectory() as d:
            docs = Path(d) / 'docs'
            docs.mkdir()
            (docs / 'README.md').write_text('[a](a.md) [gone](gone.md)')
            (docs / 'a.md').write_text('# A')
            (docs / 'b.md').write_text('# B')
            found = docs_check.problems(Path(d))
            self.assertEqual(len(found), 2)
            self.assertTrue(any('gone.md' in x for x in found) and any('b.md: not listed' in x for x in found))


if __name__ == '__main__':
    unittest.main()
