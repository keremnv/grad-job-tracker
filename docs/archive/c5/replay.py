"""Python 3.11+. Input JSON rows [opaque key, [[epoch, company, title, location, digest], ...]]."""

import json
import math
import sys
from collections import Counter, defaultdict

overlap = {
    int(k): {int(y): float(s or 0) for y, s in a}
    for k, a in json.load(open(sys.argv[2]))
}
data = json.load(open(sys.argv[1]))
assert len({k for k, rows in data}) == len(data)


def grams(s):
    return {
        piece[i : i + 3]
        for word in (s or "").lower().split()
        for piece in ["  " + word + " "]
        for i in range(len(piece) - 2)
    }


def sim(a, b):
    return len(a & b) / max(1, len(a | b))


def bm25(q, docs):
    counts = [Counter(s.split()) for s in docs]
    n = len(counts)
    avg = sum(c.total() for c in counts) / n or 1
    df = Counter(w for c in counts for w in c)
    weights = {w: math.log((n + 1) / (df[w] + 0.5)) for w in set(q.split())}
    return [
        sum(
            idf * c[w] * 2.2 / (c[w] + 1.2 * (0.25 + 0.75 * c.total() / avg))
            for w, idf in weights.items()
            if c[w]
        )
        for c in counts
    ]


stats = defaultdict(Counter)
queries = Counter()


def test(name, scores, i, budget):
    s = stats[name, budget]
    s["cost"] += min(budget, sum(x > 0 for x in scores))
    if i is None or scores[i] <= 0:
        return
    ahead = sum(x > scores[i] for x in scores)
    tied = scores.count(scores[i])
    s["certain"] += ahead + tied <= budget
    s["expected"] += max(0, min(1, (budget - ahead) / tied))
    s["possible"] += ahead < budget


for key, rows in data:
    for j in range(1, len(rows)):
        d, c, t, l, h = rows[j]
        if t == rows[j - 1][2]:
            continue
        if rows[j - 1][0] == d:
            queries["tied_times_excluded"] += 1
            break
        pool = {
            k: prev for k, hist in data for prev in hist if prev[0] < d and prev[1] == c
        }
        queries["n"] += 1
        queries["pool"] += len(pool)
        queries["changed_body"] += rows[j - 1][4] != h
        queries["same_location"] += rows[j - 1][3] == l
        queries[c] += 1
        if not pool:
            break
        i = list(pool).index(key) if key in pool else None
        titles = [v[2] for v in pool.values()]
        body = [int(bool(h) and h == v[4]) for v in pool.values()]
        exact = [int(t == title) for title in titles]
        bm = bm25(t, titles)
        tri = [sim(grams(t), grams(title)) for title in titles]
        loc = [sim(grams(l), grams(v[3])) for v in pool.values()]
        combo = [a + 0.25 * b for a, b in zip(tri, loc)]
        both = [2 * f + v for f, v in zip(body, combo)]
        index = overlap[key]
        assert index.keys() <= pool.keys()
        lex = [index.get(k, 0) for k in pool]
        for cutoff in (1, 3, 5, 10):
            test("indexed_terms", lex, i, cutoff)
        if i is not None and sum(x >= both[i] for x in both) > 5:
            queries["rescued_at_5"] += int(
                lex[i] > 0 and sum(x >= lex[i] for x in lex) <= 5
            )
        if i is not None and (lex[i] == 0 or sum(x >= lex[i] for x in lex) > 5):
            queries["lex_misses"] += 1

        for cap in (1, 3, 5, 10):
            selected = set()
            for scores in (both, lex):
                cut = sorted(scores, reverse=True)[min(cap, len(scores)) - 1]
                selected.update(j for j, x in enumerate(scores) if x > 0 and x >= cut)
            out = stats["union_with_ties", cap]
            out["cost"] += len(selected)
            out["certain"] += i in selected
            out["expected"] += i in selected
            out["possible"] += i in selected
            if cap == 5 and i not in selected:
                print("miss", c, rows[j - 1][2], t)

        def fuse(scores):
            ordered = sorted(scores, reverse=True)
            ranks = {v: 1 / (60 + rank) for rank, v in enumerate(ordered, 1) if v > 0}
            return [ranks.get(x, 0) for x in scores]

        fusion = [a + b + 2 * f for a, b, f in zip(fuse(combo), fuse(bm), body)]
        for name, scores in [
            ("fusion", fusion),
            ("exact", exact),
            ("fingerprint", body),
            ("bm25", bm),
            ("trigram", tri),
            ("title_location", combo),
            ("combined", both),
        ]:
            for cap in (1, 3, 5, 10, len(data)):
                test(name, scores, i, cap)
        break
print(queries.most_common(12), queries["rescued_at_5"], queries["lex_misses"])
for pair, s in stats.items():
    print(*pair, s["certain"], round(s["expected"], 2), s["possible"], s["cost"])
