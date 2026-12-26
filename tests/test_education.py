"""Explicit educational evidence, with review for uncertain scope."""
from test_conditions import AVAILABLE, document
import unittest

if AVAILABLE:
    from jobwatch.analysis import runtime, nodes
    from jobwatch.analysis.evaluation import MemoryArtifacts


@unittest.skipUnless(AVAILABLE, "Install .[analysis]")
class EducationTests(unittest.TestCase):
    def extract(self, text):
        source = document("<p>" + text + "</p>")
        report = runtime.run(MemoryArtifacts(), source, outputs=("education",))
        self.assertFalse(report["failures"])
        claims = report["results"]["education"]
        projected = nodes.projection(source)["text"]
        for item in claims["candidates"] + claims["unresolved"]:
            for span in item["evidence"]:
                self.assertEqual(projected[span["start_offset"]:span["end_offset"]], span["exact_quote"])
        return [c["detail"] for c in claims["candidates"] if not c["review_reasons"]]

    def test_explicit_requirements(self):
        for phrase, level in (("BSc required", "bachelor"), ("A-levels required", "A-level"),
                              ("Master’s degree preferred", "master"), ("HND required", "HND")):
            self.assertEqual(self.extract(phrase)[0]["degree_level"], level)
        claim, = self.extract("🎓 You must have a degree with at least a 2:1.")
        self.assertEqual((claim["classification_code"], claim["grade_comparator"]), ("UK_2_1", "at_least"))

    def test_abstention(self):
        for phrase in ("Degree or equivalent experience required", "A degree is not required",
                       "You must be studying for a degree", "Required: 2:1", "A first-class degree is required", "A degree is desirable for some roles",
                       "Would a degree be required?", "Degree required. HND preferred."):
            with self.subTest(phrase):
                self.assertFalse(self.extract(phrase))
