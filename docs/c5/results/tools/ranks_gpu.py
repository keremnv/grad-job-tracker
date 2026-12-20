"""Recompute per-query ranks for every run in WORKDIR with the evaluate() procedure of the
benchmark.py in CODE_DIR, on the given device, and compare with each metrics.json.

Usage: python ranks_gpu.py CODE_DIR WORKDIR DEVICE [--fixed-numerics]
Writes WORKDIR/ranks.json and WORKDIR/ranks-check.json. Evaluation only.
"""

import importlib.util
import json
import sys
from pathlib import Path

import torch
from torch.nn import functional as F
from transformers import AutoModel, AutoTokenizer

code, work, device = Path(sys.argv[1]), Path(sys.argv[2]), torch.device(sys.argv[3])
if "--fixed-numerics" in sys.argv:
    torch.set_float32_matmul_precision("highest")
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cudnn.benchmark = False
    torch.use_deterministic_algorithms(True, warn_only=True)
spec = importlib.util.spec_from_file_location("bench", code / "benchmark.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)
torch.set_num_threads(4)
a, b, pos, neg, gold, report = bench.load(work / "wdc.zip")
K = (1, 3, 5, 10, 50)


def ranks_for(path):
    tok = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model = AutoModel.from_pretrained(path, local_files_only=True).to(device).eval()

    def enc(text):
        batch = tok(
            text, padding=True, truncation=True, max_length=48, return_tensors="pt"
        ).to(device)
        z = model(**batch).last_hidden_state
        w = batch.attention_mask[..., None]
        return F.normalize((z * w).sum(1) / w.sum(1), dim=-1)

    with torch.no_grad():
        many = lambda t: torch.cat([enc(t[i : i + 64]) for i in range(0, len(t), 64)])
        x = many([a[i] for i, j in gold])
        y = many(b)
        s = (x @ y.T).round(decimals=6)
        idx = torch.arange(len(gold), device=device)
        tgt = torch.tensor([j for i, j in gold], device=device)
        r = (s >= s[idx, tgt][:, None]).sum(1)
    return r.cpu().tolist()


out, check = {}, {}
for run in sorted(work.glob("run-*")):
    m = json.loads((run / "metrics.json").read_text())
    path = run / "encoder" if (run / "encoder").exists() else work / "mini"
    r = ranks_for(path)
    hits = {str(k): sum(x <= k for x in r) for k in K}
    out[run.name] = r
    check[run.name] = dict(match=hits == m["hits"], recomputed=hits, metrics=m["hits"])
    print(run.name, "ranks reproduce metrics.json:", hits == m["hits"], flush=True)
(work / "ranks.json").write_text(json.dumps(out))
(work / "ranks-check.json").write_text(json.dumps(check, indent=1))
