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

    def test_missing_skip_continues_and_charges(self):
        stop_log, _ = self.run_h()
        hit = stop_log["trace"][2]["selected"]
        del self.pages[hit]
        stopped, _ = self.run_h()
        self.assertEqual((stopped["stop"], stopped["misses"]), ("uncaptured", 1))
        skipped, rows = crawl(self.s, "H", 41, 30, 999999, missing="skip")
        self.assertEqual(skipped["misses"], 1)
        self.assertNotEqual(skipped["stop"], "uncaptured")
        miss = [t for t in skipped["trace"] if t["state"] == "uncaptured"]
        self.assertEqual((len(miss), miss[0]["reward"]), (1, 0))
        charged = sum(self.pages[t["selected"]]["requests"] for t in skipped["trace"] if t["selected"] in self.pages)
        self.assertEqual(skipped["requests"], charged + skipped["misses"])
        self.assertGreater(len(skipped["trace"]), len(stopped["trace"]))
        self.assertIn(None, [d for _, d, _ in rows])
        for b in range(1, 25):
            self.assertLessEqual(crawl(self.s, "R", 3, b, 999999, missing="skip")[0]["requests"], b)
        with self.assertRaises(ValueError):
            crawl(self.s, "H", 41, 30, 999999, missing="other")

    def test_balance(self):
        from replay import balance

        _, rows = self.run_h()
        b = balance(rows)
        self.assertEqual(b["direct_pos"] + b["direct_neg"] + b["direct_unknown"], len(rows))
        self.assertEqual(b["direct_pos"], 3)
        self.assertEqual(balance([]), {k: 0 for k in b})

    def test_ranking_ap(self):
        from replay import heuristic, ranking_ap, ranking_set

        texts, d, useful = ranking_set(self.s)
        self.assertEqual(len(texts), len(d))
        self.assertTrue(all("firm0" not in t for t in texts))
        self.assertTrue(all(u == 1 for y, u in zip(d, useful) if y == 1))
        ap = ranking_ap(lambda xs: [heuristic(t) for t in xs], self.s, 1)
        self.assertTrue(ap is None or 0.0 <= ap <= 1.0)
        perfect = {t: y for t, y in zip(texts, d) if y is not None}
        self.assertEqual(ranking_ap(lambda xs: [perfect[t] for t in xs], self.s, 1), 1.0)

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


class TestCallLog(unittest.TestCase):
    def test_metadata_only(self):
        import json
        from pathlib import Path

        from jevcrawl.decide.client import Evaluation

        class Fake:
            async def evaluate(self, body):
                raw = {"id": "gen-1", "usage": {"input_tokens": 7, "cost": 0.25, "detail": {"x": 1}}}
                return Evaluation("fixture-rev", {q: 0.5 for q in body["questions"]}, 7, 0, raw)

            async def aclose(self):
                pass

        site = fixtures()[0]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "calls.jsonl"
            scorer = JevScorer(tmp, 1, "fixture-rev", 0.1, Fake(), calls_log=path)
            try:
                crawl(site, "J", 41, 3, 999999, scorer)
            finally:
                scorer.close()
            lines = [json.loads(x) for x in path.read_text().splitlines()]
            self.assertTrue(lines)
            self.assertEqual({x["answered"] for x in lines}, {"fixture-rev"})
            self.assertEqual(scorer.reported_cost, 0.25 * len(lines))
            self.assertEqual(scorer.models["fixture-rev"], len(lines))
            self.assertNotIn("https", path.read_text())
            self.assertNotIn("detail", path.read_text())


class TestLabels(unittest.TestCase):
    def test_greenhouse_ids_unify(self):
        from annotate import is_posting_url, judge, key_for

        embedded = "https://www.firm.example/jobs/firmltd/graduate-software-engineer-2027/?gh_jid=1234567890"
        hosted = "https://job-boards.eu.greenhouse.io/firmltd/jobs/1234567890"
        self.assertTrue(is_posting_url(embedded))
        self.assertEqual(key_for(embedded), key_for(hosted))
        self.assertEqual(key_for(hosted), "gh:1234567890")
        self.assertFalse(is_posting_url("https://www.firm.example/jobs/"))
        self.assertEqual(judge("Graduate Software Engineer", "Cambridge, UK", embedded)[0], "pos")
        self.assertEqual(judge("Graduate Software Engineer", "", embedded)[0], "amb")

    def test_rules_v3_location_and_family(self):
        from annotate import clean_title, judge, window_after

        url = "https://www.firm.example/jobs/x/graduate-software-engineer/?gh_jid=1"
        cc = ["Cambridge Consultants"]
        # the employer's own name is not a location
        self.assertEqual(judge("Graduate Software Engineer", "at Cambridge Consultants", url, True, cc)[0], "amb")
        self.assertEqual(judge("Graduate Software Engineer", "Cambridge, UK", url, True, cc)[0], "pos")
        body = "You must be able to work in the UK without restrictions."
        self.assertEqual(judge("Graduate Software Engineer", "", url, True, cc, body=body)[0], "pos")
        # declared location decides on a posting page; a multi-city list with a UK place counts
        self.assertEqual(judge("Software Intern", "London", url, True, location='"Lund, Sweden"')[0], "amb")
        self.assertEqual(judge("Graduate Quant Developer", "London, New York Apply", url, True)[0], "pos")
        self.assertEqual(judge("Technology Intern", " - New York - 2027 New York Apply", url, True)[0], "amb")
        # rows keep the neighbouring-row veto
        self.assertEqual(judge("Graduate Developer", "London New York", url)[0], "amb")
        # family from title or slug only, not banner text
        self.assertEqual(judge("Graduate RF Engineer", "technology", "https://f.example/jobs/a/rf-engineer/?gh_jid=2", True,
                               location='"Cambridge, UK"')[0], "neg")
        self.assertEqual(clean_title("Job Application for Quant Developer at Firm"), "Quant Developer at Firm")
        self.assertEqual(clean_title("Graduate AI Engineer (2027 start) | Firm"), "Graduate AI Engineer (2027 start)")
        self.assertEqual(window_after("Back Graduate AI Engineer Cambridge, UK Apply", ["", "Graduate AI Engineer"], 12), " Cambridge, ")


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
