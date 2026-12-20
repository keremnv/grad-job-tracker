"""Frozen open encoders on test and development queries (CPU, four threads).

Usage: python frozen_local.py ARCHIVE MODELS_DIR OUTDIR NAME[:MAXLEN] ...
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import all_ranks, load, save
from encoders import MODELS, Encoder, fetch, scores


def main(archive, root, out, specs):
    import torch

    torch.set_num_threads(4)
    d = load(archive)
    a, b, gold, dev = d["a"], d["b"], d["gold"], d["dev"]
    for spec in specs:
        name, _, length = spec.partition(":")
        length = int(length or 48)
        if (Path(out) / f"frozen-{name}-len{length}.json").exists():
            print(spec, "already done", flush=True)
            continue
        info = fetch(name, root)
        started = time.perf_counter()
        enc = Encoder(Path(root) / name, info["pooling"], length, info["prefix"])
        x = enc.many([a[i] for i, j in gold])
        y = enc.many(b)
        z = enc.many([a[i] for i, ps, ns in dev])
        test = scores(x, y)
        rec = save(
            out,
            f"frozen-{name}-len{length}",
            dict(
                system=f"frozen {name}",
                family="frozen_local",
                model=info,
                max_length=length,
                seconds=round(time.perf_counter() - started, 1),
                **all_ranks(test, scores(z, y), d),
            ),
            test,
        )
        print(
            spec,
            "test",
            rec["test_hits"],
            "neutral",
            rec["test_neutral_hits"],
            "dev",
            rec["dev_hits"],
            f"{rec['seconds']}s",
            flush=True,
        )


if __name__ == "__main__":
    assert all(s.partition(":")[0] in MODELS for s in sys.argv[4:])
    main(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:])
