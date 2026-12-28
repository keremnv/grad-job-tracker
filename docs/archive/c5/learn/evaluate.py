"""Evaluate held-out retrieval against replay keys. No use of training embeddings for test records."""

import json
import math
import sys
from collections import Counter

import torch

torch.set_num_threads(2)
data = json.load(open(sys.argv[1]))
over = {int(k): dict(v) for k, v in json.load(open(sys.argv[2]))}


def grams(s):
    return {
        p[i : i + 3]
        for w in (s or "").lower().split()
        for p in ["  " + w + " "]
        for i in range(len(p) - 2)
    }


def sim(a, b):
    a, b = grams(a), grams(b)
    return len(a & b) / max(1, len(a | b))


def top(vals, k, positive=False):
    cut = sorted(vals, reverse=True)[min(k, len(vals)) - 1]
    return {j for j, v in enumerate(vals) if v >= cut and (v > 0 or not positive)}


def index(r):
    return idx[r[2], r[3] or ""]


for path in sys.argv[3:]:
    base, scores, idx, fold = torch.load(path, weights_only=True)
    result = Counter()
    for k, h in data:
        changes = [r for p, r in zip(h, h[1:]) if p[2] != r[2]]
        if not changes:
            continue
        q = changes[0]
        candidates = {
            key: r for key, hist in data for r in hist if r[0] < q[0] and r[1] == q[1]
        }
        gold = list(candidates).index(k)
        values = list(candidates.values())
        lex = [over[k].get(key, 0) for key in candidates]
        both = [
            sim(r[2], q[2])
            + 0.25 * sim(r[3], q[3])
            + 2 * int(bool(q[4]) and q[4] == r[4])
            for r in values
        ]
        classic = top(lex, 3, True) | top(both, 3, True)
        result["queries"] += 1
        result["classic"] += gold in classic
        result["cost"] += len(classic)
        titleloc = [sim(r[2], q[2]) + 0.25 * sim(r[3], q[3]) for r in values]
        previous = {}
        for name in ("base", "sc", "ucl", "titleloc"):
            vec = base if name in ("titleloc", "base") else scores[fold[q[1]], name]
            vals = (
                (vec[[index(r) for r in values]] @ vec[index(q)])
                .round(decimals=6)
                .tolist()
            )
            if name == "titleloc":
                vals = titleloc
            assert all(math.isfinite(v) for v in vals)
            for cap in (1, 3, 5, 10):
                selected = top(vals, cap)
                if name == "base":
                    previous[cap] = gold in selected
                if (gold in selected) != previous[cap]:
                    result[name, cap, "win" if gold in selected else "loss"] += 1
                merged = selected | top(lex, 3, True)
                result[name, cap, "lex_hits"] += gold in merged
                result[name, cap, "lex_pairs"] += len(merged)
                result[name, cap, "strict_hits"] += (
                    sum(x >= vals[gold] for x in vals) <= cap
                )
                result[name, cap, "hits"] += gold in selected
                result[name, cap, "pairs"] += len(selected)
                result[name, cap, "extra"] += gold in selected - classic
                result[name, cap, "added"] += len(selected - classic)
    print(path, result["queries"], result["classic"], result["cost"])
    for name in ("base", "sc", "ucl", "titleloc"):
        print(
            name,
            [
                [
                    result[name, k, a]
                    for a in (
                        "hits",
                        "pairs",
                        "extra",
                        "added",
                        "lex_hits",
                        "lex_pairs",
                        "strict_hits",
                        "win",
                        "loss",
                    )
                ]
                for k in (1, 3, 5, 10)
            ],
        )
