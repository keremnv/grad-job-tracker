"""Opt-in actual Scrapy engine test. No network or database."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("scrapy") and importlib.util.find_spec("protego"),
                     "install the crawler-evaluation extra")
class ScrapyFrameworkProbeTests(unittest.TestCase):
    def test_guarded_engine_replays_all_fixtures_with_receipts(self):
        root = Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [sys.executable, str(root / "docs/ontology/m6/scrapy_framework_probe.py")],
            cwd=root, capture_output=True, text=True, timeout=45, check=True,
        )
        report = json.loads(proc.stdout)
        self.assertEqual(report["summary"]["guarded"],
                         {"cases": 8, "same_fetch_trace": 8, "same_candidates": 8})
        guarded = [case for case in report["cases"] if case["arm"] == "guarded"]
        for case in guarded:
            with self.subTest(case=case["case"]):
                self.assertEqual(case["attempt_receipts"], len(case["fetches"]))
                self.assertFalse(any("unapproved.example.net" in u for u in case["fetches"]))
                self.assertFalse(case["guard_denials"])
