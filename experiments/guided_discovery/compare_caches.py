"""Compare Jev decision caches answer by answer (aggregates only; keys are hashes, never printed).

Each cache maps sha256(model, page state, link question) to Jev's answer {"noul": p}. Two fresh runs
over the same frozen graph ask many identical questions; comparing their answers measures how stable
Jev is for the same input, separately from how much a changed answer changes a crawl.

    python compare_caches.py A.sqlite B.sqlite [C.sqlite ...] > cache_agreement.json
"""

import itertools
import json
import sqlite3
import sys

from scipy.stats import spearmanr


def load(path):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    out = {}
    for key, model, answer in con.execute("select key, model, answer from decisions"):
        try:
            out[key] = (model, float(json.loads(answer)["noul"]))
        except (ValueError, KeyError, TypeError):
            continue
    return out


def compare(a, b):
    shared = sorted(set(a) & set(b))
    x = [a[k][1] for k in shared]
    y = [b[k][1] for k in shared]
    d = [abs(p - q) for p, q in zip(x, y)]
    if not shared:
        return {"shared": 0}
    rho = spearmanr(x, y).statistic if len(shared) > 2 else None
    return {
        "shared": len(shared),
        "only_first": len(set(a) - set(b)),
        "only_second": len(set(b) - set(a)),
        "identical": sum(v == 0 for v in d) / len(d),
        "within_0.01": sum(v <= 0.01 + 1e-9 for v in d) / len(d),
        "within_0.05": sum(v <= 0.05 + 1e-9 for v in d) / len(d),
        "mean_abs_diff": sum(d) / len(d),
        "max_abs_diff": max(d),
        "spearman": None if rho is None else float(rho),
        "models": sorted({a[k][0] for k in shared} | {b[k][0] for k in shared}),
    }


def main():
    caches = {p: load(p) for p in sys.argv[1:]}
    names = {p: chr(ord("A") + i) for i, p in enumerate(sys.argv[1:])}
    out = {"sizes": {names[p]: len(c) for p, c in caches.items()}, "pairs": {}}
    for p, q in itertools.combinations(caches, 2):
        out["pairs"][f"{names[p]}-{names[q]}"] = compare(caches[p], caches[q])
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
