"""Recompute per-query ranks from preserved checkpoints with the exact evaluate() procedure
of the pinned benchmark.py, check them against each metrics.json, and run paired sign tests.

Usage: python -I ranks.py CODE_DIR WORKDIR
Writes WORKDIR/ranks.json. Evaluation only: no training, tuning or selection.
"""

import importlib.util
import json
import math
import sys
from pathlib import Path

import torch
from torch.nn import functional as F
from transformers import AutoModel, AutoTokenizer

code, work = Path(sys.argv[1]), Path(sys.argv[2])
spec = importlib.util.spec_from_file_location("pinned_benchmark", code / "benchmark.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)
torch.set_num_threads(4)
a, b, pos, neg, gold, report = bench.load(work / "wdc.zip")
K = (1, 3, 5, 10, 50)


def ranks_for(path):
    tok = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model = AutoModel.from_pretrained(path, local_files_only=True).eval()

    def enc(text):
        batch = tok(text, padding=True, truncation=True, max_length=48, return_tensors="pt")
        z = model(**batch).last_hidden_state
        w = batch.attention_mask[..., None]
        return F.normalize((z * w).sum(1) / w.sum(1), dim=-1)

    with torch.no_grad():
        many = lambda t: torch.cat([enc(t[i : i + 64]) for i in range(0, len(t), 64)])
        x = many([a[i] for i, j in gold])
        y = many(b)
        s = (x @ y.T).round(decimals=6)
        r = (s >= s[torch.arange(len(gold)), torch.tensor([j for i, j in gold])][:, None]).sum(1)
    return r.tolist()


out = {}
for run in sorted(work.glob("run-*")):
    m = json.loads((run / "metrics.json").read_text())
    path = run / "encoder" if (run / "encoder").exists() else work / "mini"
    r = ranks_for(path)
    hits = {str(k): sum(x <= k for x in r) for k in K}
    assert hits == m["hits"], (run.name, hits, m["hits"])
    out[run.name] = r
    print(run.name, "ranks reproduce metrics.json", flush=True)
(work / "ranks.json").write_text(json.dumps(out))


def sign_test(wins, losses):
    n = wins + losses
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(0, min(wins, losses) + 1)) / 2**n
    return min(1.0, 2 * tail)


print("\nPaired per-query comparison (wins/losses on hit@k; exact two-sided sign test)")
for left, right in (("hard", "sc"), ("sc", "frozen"), ("hard", "frozen"), ("dropout", "frozen")):
    for k in K:
        cells = []
        tw = tl = 0
        for seed in (41, 42, 43):
            x = out.get(f"run-{left}-{seed}")
            y = out.get("run-frozen") if right == "frozen" else out.get(f"run-{right}-{seed}")
            if x is None or y is None:
                continue
            w = sum(p <= k < q for p, q in zip(x, y))
            l = sum(q <= k < p for p, q in zip(x, y))
            tw, tl = tw + w, tl + l
            cells.append(f"s{seed} {w}/{l} p={sign_test(w, l):.3g}")
        print(f"  {left} vs {right} @{k}: " + "; ".join(cells))
# Seed-averaged per-query hit rate, then a sign test across queries.
print("\nSeed-averaged per-query comparison (queries where mean hit@k differs)")
for left, right in (("hard", "sc"),):
    for k in K:
        w = l = 0
        for q in range(len(gold)):
            hx = sum(out[f"run-{left}-{s}"][q] <= k for s in (41, 42, 43))
            hy = sum(out[f"run-{right}-{s}"][q] <= k for s in (41, 42, 43))
            w += hx > hy
            l += hy > hx
        print(f"  {left} vs {right} @{k}: better {w}, worse {l}, p={sign_test(w, l):.3g}")
