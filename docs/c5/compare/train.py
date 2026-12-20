"""Fine-tuning runs with checkpoint evaluation and a random-candidates control.

Training is ../dataset/benchmark.py run(): same seeding order, deterministic
settings, encoder, loss, optimiser and batches() for sc, hard and dropout.
The learning rate is constant, so the first n updates of a long run are the
n-update run; evaluation at a checkpoint uses no random numbers. Added:

* sc_rand: sc queries and positives plus, for each query that hard would give
  a labelled negative, one uniformly random training-pool right record that is
  not one of its positives (separate random stream). It matches hard's batch
  size without using negative labels.
* pooling (mean or cls), so other encoders train with their own pooling.

No setting is chosen from these test scores; checkpoints describe a curve.
Usage: python train.py ARCHIVE OUTDIR --model DIR --pooling mean --arms sc hard
       --seeds 41 --checkpoints 32 64 --device cpu [--save-at 32]
"""

import argparse
import hashlib
import json
import os
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load, neutral_ranks, test_ranks


def random_batches(pos, neg, seed, steps, size=32):
    """sc batches plus as many random right records as hard would add."""
    rng = random.Random(seed)
    extra_rng = random.Random(f"{seed}:random-candidates")
    positives = defaultdict(set)
    hard = defaultdict(list)
    for i, j in pos:
        positives[i].add(j)
    for i, j in neg:
        hard[i].append(j)
    left = sorted(positives)
    pool = sorted({j for i, j in pos} | {j for i, j in neg})
    for _ in range(steps):
        ix = rng.sample(left, size)
        iy = [rng.choice(sorted(positives[i])) for i in ix]
        for i in ix:
            if hard.get(i):
                while True:
                    j = extra_rng.choice(pool)
                    if j not in positives[i]:
                        iy.append(j)
                        break
        yield ix, sorted(set(iy)), positives


def run(d, model_dir, pooling, arm, seed, checkpoints, device_name, save_at, out):
    import torch
    from torch.nn import functional as F
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(4)
    torch.manual_seed(seed)
    torch.set_float32_matmul_precision("highest")
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cudnn.benchmark = False
    torch.use_deterministic_algorithms(True, warn_only=True)
    device = torch.device(device_name)
    cuda = device.type == "cuda"
    a, b, pos, neg, gold = d["a"], d["b"], d["pos"], d["neg"], d["gold"]

    def clock():
        if cuda:
            torch.cuda.synchronize()
        return time.perf_counter()

    if cuda:
        torch.cuda.reset_peak_memory_stats()
    tok = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
    model = AutoModel.from_pretrained(model_dir, local_files_only=True).to(device)

    def enc(text):
        batch = tok(
            text, padding=True, truncation=True, max_length=48, return_tensors="pt"
        ).to(device)
        z = model(**batch).last_hidden_state
        if pooling == "cls":
            v = z[:, 0]
        else:
            w = batch.attention_mask[..., None]
            v = (z * w).sum(1) / w.sum(1)
        return F.normalize(v, dim=-1)

    @torch.no_grad()
    def evaluate():
        model.eval()

        def many(text):
            return torch.cat([enc(text[i : i + 64]) for i in range(0, len(text), 64)])

        s = (many([a[i] for i, j in gold]) @ many(b).T).round(decimals=6)
        if not torch.isfinite(s).all():
            raise ValueError("nonfinite scores")
        s = s.cpu().numpy()
        model.train()
        return dict(
            test_ranks=[int(r) for r in test_ranks(s, gold)],
            test_neutral_ranks=[
                int(r)
                for r in neutral_ranks(s, [[j] for i, j in gold], d["test_copies"])
            ],
        )

    record = dict(
        arm=arm,
        seed=seed,
        model=str(model_dir),
        pooling=pooling,
        device=str(device),
        torch=torch.__version__,
        checkpoints={},
    )
    if arm == "frozen":
        started = clock()
        record["checkpoints"]["0"] = dict(
            **evaluate(), eval_seconds=round(clock() - started, 3)
        )
    else:
        steps = max(checkpoints)
        if arm == "sc_rand":
            stream = random_batches(pos, neg, seed, steps)
        else:
            stream = d["bm"].batches(pos, neg, arm, seed, steps)
        model.train()
        optim = torch.optim.AdamW(model.parameters(), lr=2e-5)
        train_seconds = 0.0
        started = clock()
        for step, (ix, iy, positives) in enumerate(stream, 1):
            if arm == "dropout":
                x = enc([a[i] for i in ix])
                y = enc([a[i] for i in ix])
                labels = torch.eye(len(ix), device=device)
            else:
                x = enc([a[i] for i in ix])
                y = enc([b[j] for j in iy])
                labels = torch.tensor(
                    [[float(j in positives[i]) for j in iy] for i in ix], device=device
                )
            targets = labels / labels.sum(1, keepdim=True)
            loss = F.cross_entropy(x @ y.T / 0.07, targets)
            if not torch.isfinite(loss):
                raise ValueError("nonfinite loss")
            optim.zero_grad()
            loss.backward()
            optim.step()
            if step in checkpoints:
                train_seconds += clock() - started
                cp = dict(
                    last_loss=loss.item(),
                    train_seconds=round(train_seconds, 3),
                    candidates_last_batch=len(iy),
                )
                if step in save_at:
                    target = Path(out) / f"encoder-{arm}-{seed}-{step}"
                    model.save_pretrained(target, safe_serialization=True)
                    tok.save_pretrained(target)
                    cp["encoder_sha256"] = hashlib.sha256(
                        (target / "model.safetensors").read_bytes()
                    ).hexdigest()
                t = clock()
                cp.update(evaluate(), eval_seconds=round(clock() - t, 3))
                record["checkpoints"][str(step)] = cp
                started = clock()
    if cuda:
        record["peak_allocated_mib"] = round(
            torch.cuda.max_memory_allocated() / 2**20, 1
        )
    return record


def main():
    p = argparse.ArgumentParser()
    p.add_argument("archive")
    p.add_argument("out", type=Path)
    p.add_argument("--model", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--pooling", choices=["mean", "cls"], default="mean")
    p.add_argument(
        "--arms",
        nargs="+",
        required=True,
        choices=["frozen", "sc", "hard", "dropout", "sc_rand"],
    )
    p.add_argument("--seeds", nargs="+", type=int, required=True)
    p.add_argument("--checkpoints", nargs="+", type=int, default=[32])
    p.add_argument("--save-at", nargs="*", type=int, default=[])
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    args = p.parse_args()
    if args.device == "cuda":
        os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    args.out.mkdir(parents=True, exist_ok=True)
    d = load(args.archive)
    for arm in args.arms:
        for seed in args.seeds if arm != "frozen" else args.seeds[:1]:
            path = args.out / f"{args.name}-{arm}-{seed}.json"
            if path.exists():
                print(path.name, "already done", flush=True)
                continue
            started = time.perf_counter()
            rec = run(
                d,
                args.model,
                args.pooling,
                arm,
                seed,
                set(args.checkpoints),
                args.device,
                set(args.save_at),
                args.out,
            )
            rec.update(
                name=args.name, wall_seconds=round(time.perf_counter() - started, 1)
            )
            path.write_text(json.dumps(rec, indent=1))
            summary = {
                k: (
                    sum(r <= 10 for r in v["test_ranks"]),
                    round(v.get("last_loss", 0), 4),
                )
                for k, v in rec["checkpoints"].items()
            }
            print(
                args.name,
                arm,
                seed,
                "hits@10/loss by step",
                summary,
                f"{rec['wall_seconds']}s",
                flush=True,
            )


if __name__ == "__main__":
    main()
