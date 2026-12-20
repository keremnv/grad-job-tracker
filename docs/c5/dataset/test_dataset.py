import json
import random
import tempfile
import unittest
from pathlib import Path

from benchmark import batches, load
from recruitment import build


class TestDataset(unittest.TestCase):
    def test_history(self):
        a = [1, "company", "dev", "city", "same"]
        b = [2, "company", "dev ii", "city", "same"]
        c = [3, "company", "dev iii", "city", "other"]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            info = build([[1, [a, b, c]], [2, [a]], [3, [c]]], [], out)
            self.assertEqual(info["counts"]["same_body"], 1)
            self.assertEqual(info["counts"]["inspect"], 1)
            cases = [
                json.loads(s) for s in (out / "review.jsonl").read_text().splitlines()
            ]
            self.assertEqual({x["other"] for x in cases if "other" in x}, {2})
            self.assertEqual(len({x["fold"] for x in cases}), 1)
            self.assertTrue(all(x["verdict"] is None for x in cases))

    def test_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "x"
            f.write_bytes(b"broken")
            with self.assertRaises(ValueError):
                load(f)

    def test_public_split(self):
        a, b, p, n, gold, report = load(Path("wdc.zip"))
        self.assertEqual(
            (len(a), len(b), len(p), len(n), len(gold)), (5000, 5000, 5564, 8781, 500)
        )
        for field in (0, 1):
            self.assertFalse({x[field] for x in p + n} & {x[field] for x in gold})
        self.assertEqual(report["cluster_disagreements"]["test"], 213)

    def test_paired_batches(self):
        pos = [(i, 100 + i) for i in range(40)] + [(0, 200), (3, 201)]
        neg = [(i, 300 + i) for i in range(0, 40, 2)] + [(5, 100)]
        sc = list(batches(pos, neg, "sc", 41, 6))
        hard = list(batches(pos, neg, "hard", 41, 6))
        positives = sc[0][2]
        rng = random.Random(41)  # the original single-stream draw order
        left = sorted(positives)
        for (ix, iy, _), (hx, hy, _) in zip(sc, hard):
            self.assertEqual(ix, hx)
            self.assertEqual(ix, rng.sample(left, 32))
            expected = sorted({rng.choice(sorted(positives[i])) for i in ix})
            self.assertEqual(iy, expected)
            self.assertTrue(set(iy) <= set(hy))
            extra = set(hy) - set(iy)
            self.assertTrue(extra <= {j for _, j in neg})
            self.assertTrue(all(any(j in positives[i] for j in iy) for i in ix))
        self.assertEqual(hard, list(batches(pos, neg, "hard", 41, 6)))
