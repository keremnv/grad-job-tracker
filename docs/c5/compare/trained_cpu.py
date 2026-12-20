"""Score stored 32-update CPU encoders on test (benchmark and copy-neutral).

Usage: python trained_cpu.py ARCHIVE RUNS_DIR RANKS_JSON OUTDIR
RUNS_DIR holds run-<arm>-<seed>/encoder from ../dataset/gpu.sh on CPU;
RANKS_JSON is the earlier rank recomputation, used as a check.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import all_ranks, load, save
from encoders import Encoder, scores


def main(archive, runs, ranks_json, out):
    import torch

    torch.set_num_threads(4)
    d = load(archive)
    a, b, gold = d["a"], d["b"], d["gold"]
    reference = json.loads(Path(ranks_json).read_text())
    for run in sorted(Path(runs).glob("run-*-*/encoder")):
        name = run.parent.name
        enc = Encoder(run, "mean", 48)
        test = scores(enc.many([a[i] for i, j in gold]), enc.many(b))
        ranks = all_ranks(test, None, d)
        same = [int(r) for r in ranks["test_ranks"]] == reference[name]
        _, arm, seed = name.split("-")
        rec = save(
            out,
            f"trained-cpu-minilm-{arm}-{seed}",
            dict(
                system=f"MiniLM {arm} 32 updates (CPU)",
                family="trained",
                arm=arm,
                seed=int(seed),
                matches_earlier_ranks=same,
                **ranks,
            ),
            test,
        )
        print(
            name,
            rec["test_hits"],
            "neutral",
            rec["test_neutral_hits"],
            "matches",
            same,
            flush=True,
        )


if __name__ == "__main__":
    main(*sys.argv[1:5])
