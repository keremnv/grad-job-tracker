import copy
import tempfile
import unittest

from controls import fixtures
from replay import crawl, direct, hub, redact, train
from signals import JevScorer


class TestReplay(unittest.TestCase):
    def setUp(self):
        self.s = fixtures()[0]
        self.root = self.s["root"]
        self.pages = self.s["pages"]

    def run_h(self, b=30, cap=999999):
        return crawl(self.s, "H", 41, b, cap)

    def test_deterministic(self):
        self.assertEqual(
            crawl(self.s, "R", 42, 10, 999999), crawl(self.s, "R", 42, 10, 999999)
        )

    def test_targets_cannot_change_policy(self):
        def order():
            return [x["selected"] for x in self.run_h()[0]["trace"]]

        initial = order()
        for x in self.pages.values():
            x["targets"] = []
        self.assertEqual(initial, order())

    def test_hub_and_dedup(self):
        log, rows = self.run_h()
        self.assertEqual(sum(d == 1 for _, d, _ in rows), 3)
        self.assertEqual(log["yield_count"], 2)
        self.assertIn((0, 1), [(d, h) for _, d, h in rows])
        self.assertTrue(
            any(x["selected"].startswith("https://ats.") for x in log["trace"])
        )
        self.assertEqual(len(log["trace"]), len(self.pages))

    def test_unobserved_and_failure(self):
        self.assertIsNone(direct(self.pages[self.root + "err"]))
        self.assertEqual(direct(self.pages[self.root + "old"]), 0)
        self.assertIsNone(
            hub(
                self.root + "team", {self.root + "team": self.pages[self.root + "team"]}
            )
        )
        self.assertEqual(hub(self.root + "team", self.pages), 1)
        self.assertEqual(hub(self.root + "team", self.pages, 1), 0)
        self.assertIsNone(direct(dict(targets=[], state="partial")))

    def test_budget_and_known(self):
        self.assertEqual(self.run_h(1)[1], [])
        self.assertEqual(self.run_h(cap=999)[0]["requests"], 0)
        self.s["known"] = ["one"]
        self.assertEqual(self.run_h()[0]["yield_count"], 1)
        for b in range(1, 25):
            self.assertLessEqual(self.run_h(b)[0]["requests"], b)

    def test_missing_not_negative(self):
        del self.pages[self.root]
        log, rows = self.run_h()
        self.assertEqual(log["stop"], "uncaptured")
        self.assertFalse(rows)

    def test_features(self):
        _, rows = self.run_h()
        self.assertTrue(all("https:" not in f and "firm0" not in f for f, d, h in rows))
        self.assertIsNone(train([("a", None, 0), ("b", 1, 0)]))

    def test_redaction(self):
        site = {"redact": ["Acme Ltd", "acme.example", "REQ-123"]}
        self.assertEqual(
            redact("Join ACME LTD at acme.example, REQ-123", site),
            "Join EMPLOYER at EMPLOYER, EMPLOYER",
        )
        self.assertEqual(redact("plain text", {}), "plain text")

    def test_probability(self):
        event = crawl(self.s, "R", 1, 10, 999999)[0]["trace"][1]
        self.assertEqual(event["probability"], 1 / len(event["frontier"]))

    def test_jev_interface_no_network(self):
        from jevcrawl.decide.client import Evaluation

        calls = []

        class Fake:
            async def evaluate(self, body):
                calls.append(copy.deepcopy(body))
                return Evaluation(
                    body["model"], {q: 0.5 for q in body["questions"]}, 100
                )

            async def aclose(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            scorer = JevScorer(tmp, 1, "fixture", 0.1, Fake())
            try:
                crawl(self.s, "J", 41, 2, 999999, scorer)
                crawl(self.s, "J", 41, 2, 999999, scorer)
                self.assertEqual(len(calls), 1)
                self.assertEqual(
                    len(calls[0]["questions"]), 2 * len(self.pages[self.root]["links"])
                )
                self.assertNotIn("targets", str(calls[0]["state"]))
            finally:
                scorer.close()


class TestTenantScope(unittest.TestCase):
    def test_only_approved_tenant_path_is_in_scope(self):
        from hashlib import sha256
        from pathlib import Path

        from snapshots import convert

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            html = (
                b'<html><body><a href="https://ats.example/acme/jobs/1">Graduate engineer</a>'
                b'<a href="https://ats.example/other/jobs/2">Other tenant</a></body></html>'
            )
            (folder / "home.html").write_bytes(html)
            url = "https://site.example/"
            rec = dict(url=url, state="partial", targets=[], file="home.html", requests=1,
                       bytes=len(html), sha256=sha256(html).hexdigest())
            site = dict(group="demo", hosts=["site.example", "ats.example"],
                        prefixes={"ats.example": ["/acme"]}, root=url, records=[rec])
            links = [x["url"] for x in convert(folder, site)["pages"][url]["links"]]
            self.assertEqual(links, ["https://ats.example/acme/jobs/1"])


class TestImport(unittest.TestCase):
    def test_external_transition_and_digest(self):
        from hashlib import sha256
        from pathlib import Path

        from snapshots import convert

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            html = b'<html><body><nav><a href="https://ats.example/jobs#top">Graduate jobs</a><a href="https://other.example/jobs">Ignored</a></nav></body></html>'
            (folder / "home.html").write_bytes(html)
            url = "https://site.example/"
            rec = dict(
                url=url,
                state="partial",
                targets=[],
                file="home.html",
                requests=1,
                bytes=len(html),
                sha256=sha256(html).hexdigest(),
            )
            site = dict(
                group="demo",
                hosts=["site.example", "ats.example"],
                root=url,
                records=[rec],
            )
            graph = convert(folder, site)
            self.assertEqual(
                [x["url"] for x in graph["pages"][url]["links"]],
                ["https://ats.example/jobs"],
            )
            rec["sha256"] = "wrong"
            with self.assertRaises(ValueError):
                convert(folder, site)
