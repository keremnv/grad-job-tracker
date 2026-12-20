"""Untrained lexical systems on WDC-B Small titles.

trigram, bm25, exact and fusion copy the definitions in ../replay.py (the
private pilot's classical routes) without retuning. The *_norm variants apply
one fixed normalisation (NFKC, lowercase, alphanumeric tokens). Usage:
python lexical.py ARCHIVE OUTDIR
"""

import math
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict

import numpy as np

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from common import all_ranks, load, save


def grams(s):  # ../replay.py
    return {
        piece[i : i + 3]
        for word in (s or "").lower().split()
        for piece in ["  " + word + " "]
        for i in range(len(piece) - 2)
    }


def norm_tokens(s):
    return re.findall(r"[0-9a-z]+", unicodedata.normalize("NFKC", s or "").lower())


def jaccard_matrix(qsets, dsets):
    index = defaultdict(list)
    for d, s in enumerate(dsets):
        for g in s:
            index[g].append(d)
    size = np.array([len(s) for s in dsets], dtype=np.float64)
    out = np.zeros((len(qsets), len(dsets)))
    for q, s in enumerate(qsets):
        inter = np.zeros(len(dsets))
        for g in s:
            inter[index.get(g, [])] += 1
        union = len(s) + size - inter
        out[q] = inter / np.maximum(1, union)
    return out


def dice_matrix(qsets, dsets):
    j = jaccard_matrix(qsets, dsets)
    return 2 * j / (1 + j)  # Dice = 2J / (1 + J) for sets


def bm25_matrix(qtoks, dtoks):  # ../replay.py: k1 1.2, b 0.75, idf log((n+1)/(df+0.5))
    counts = [Counter(t) for t in dtoks]
    n = len(counts)
    avg = sum(c.total() for c in counts) / n or 1
    df = Counter(w for c in counts for w in c)
    post = defaultdict(list)
    for d, c in enumerate(counts):
        for w, tf in c.items():
            post[w].append((d, tf))
    out = np.zeros((len(qtoks), n))
    for q, toks in enumerate(qtoks):
        for w in set(toks):
            idf = math.log((n + 1) / (df[w] + 0.5))
            for d, tf in post.get(w, ()):
                out[q, d] += (
                    idf
                    * tf
                    * 2.2
                    / (tf + 1.2 * (0.25 + 0.75 * counts[d].total() / avg))
                )
    return out


def rrf(scores):  # ../replay.py fuse(): tied scores share the worst rank's weight
    out = np.zeros_like(scores)
    for q, row in enumerate(scores):
        ordered = sorted(row.tolist(), reverse=True)
        weight = {v: 1 / (60 + r) for r, v in enumerate(ordered, 1) if v > 0}
        out[q] = [weight.get(x, 0) for x in row.tolist()]
    return out


def main(archive, out):
    d = load(archive)
    a, b, gold, dev = d["a"], d["b"], d["gold"], d["dev"]
    queries = {"test": [a[i] for i, j in gold], "dev": [a[i] for i, ps, ns in dev]}
    btri = [grams(t) for t in b]
    bnorm = [norm_tokens(t) for t in b]
    systems = {
        "exact": lambda qs: np.array([[float(q == t) for t in b] for q in qs]),
        "exact_norm": lambda qs: np.array(
            [
                [float(" ".join(norm_tokens(q)) == " ".join(t)) for t in bnorm]
                for q in qs
            ]
        ),
        "trigram": lambda qs: jaccard_matrix([grams(q) for q in qs], btri),
        "word_dice_norm": lambda qs: dice_matrix(
            [set(norm_tokens(q)) for q in qs], [set(t) for t in bnorm]
        ),
        "bm25": lambda qs: bm25_matrix([q.split() for q in qs], [t.split() for t in b]),
        "bm25_norm": lambda qs: bm25_matrix([norm_tokens(q) for q in qs], bnorm),
    }
    raw = {}
    for name, fn in systems.items():
        started = time.perf_counter()
        sc = {split: np.round(fn(qs), 6) for split, qs in queries.items()}
        raw[name] = sc
        rec = save(
            out,
            name,
            dict(
                system=name,
                family="lexical",
                **all_ranks(sc["test"], sc["dev"], d),
                seconds=round(time.perf_counter() - started, 2),
            ),
            sc["test"],
        )
        print(
            name,
            "test",
            rec["test_hits"],
            "neutral",
            rec["test_neutral_hits"],
            "dev",
            rec["dev_hits"],
            f"{rec['seconds']}s",
            flush=True,
        )
    for name, parts in {
        "fusion": ("trigram", "bm25"),
        "fusion_norm": ("trigram", "bm25_norm"),
    }.items():
        sc = {
            split: np.round(sum(rrf(raw[p][split]) for p in parts), 6)
            for split in queries
        }
        rec = save(
            out,
            name,
            dict(
                system=name,
                family="lexical",
                parts=list(parts),
                **all_ranks(sc["test"], sc["dev"], d),
            ),
            sc["test"],
        )
        print(
            name,
            "test",
            rec["test_hits"],
            "neutral",
            rec["test_neutral_hits"],
            "dev",
            rec["dev_hits"],
            flush=True,
        )


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
