"""Public WDC-B Small retrieval control. No connection to the job database."""

import argparse
import csv
import hashlib
import io
import json
import os
import platform
import random
import time
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

REV = "41d1bb3c616e2f24ac877b38aa3205bdbad33771"
URL = f"https://raw.githubusercontent.com/wbsg-uni-mannheim/SC-Block/{REV}/data/deepmatcher/wdc_block_small.zip"
SHA = "78a18ef26866d0979a8d3d802b52e74cdfcd96c52ce97e04375c9f830a3c39d3"


def load(path):
    if not path.exists():
        with urllib.request.urlopen(URL, timeout=90) as resp:
            body = resp.read()
        if hashlib.sha256(body).hexdigest() != SHA:
            raise ValueError("Unexpected benchmark download")
        path.write_bytes(body)
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA:
        raise ValueError("Archive digest mismatch")
    with zipfile.ZipFile(path) as z:

        def read(name):
            (member,) = [s for s in z.namelist() if s.endswith("/" + name + ".csv")]
            # Explicit UTF-8: both record tables contain non-ASCII titles, so the
            # locale default encoding must not decide the model input text.
            with z.open(member) as f:
                return list(
                    csv.DictReader(io.TextIOWrapper(f, encoding="utf-8", newline=""))
                )

        a, b, train, valid, test = map(
            read, ["tableA", "tableB", "train", "valid", "test"]
        )
    assert all(
        len(t) == 5000 and all(int(x["id"]) == i for i, x in enumerate(t))
        for t in (a, b)
    )

    def pairs(rows, label):
        return [
            (int(x["ltable_id"]), int(x["rtable_id"]))
            for x in rows
            if int(x["label"]) == label
        ]

    gold = pairs(test, 1)
    assert len(gold) == len(set(i for i, j in gold)) == 500
    left = {int(x["ltable_id"]) for x in test}
    right = {int(x["rtable_id"]) for x in test}

    def clean(label):
        return [
            (i, j) for i, j in pairs(train, label) if i not in left and j not in right
        ]

    pos, neg = clean(1), clean(0)
    assert pos and not set(pos) & set(neg)
    mismatch = {
        k: sum(
            (
                a[int(x["ltable_id"])]["cluster_id"]
                == b[int(x["rtable_id"])]["cluster_id"]
            )
            != (x["label"] == "1")
            for x in rows
        )
        for k, rows in [("train", train), ("valid", valid), ("test", test)]
    }
    report = dict(
        sha256=SHA,
        train_positives=len(pos),
        train_negatives=len(neg),
        test_queries=len(gold),
        cluster_disagreements=mismatch,
    )
    # No IDs, URLs, price or labels enter text.
    return [x["title"] for x in a], [x["title"] for x in b], pos, neg, gold, report


def batches(pos, neg, arm, seed, steps, size=32):
    """Yield (queries, right candidates, positives) for each update.

    Queries and their positives come from one stream and labelled negatives
    from another, so sc and hard train on identical queries and positives for
    a given seed and differ only in the added negatives. The query stream is
    unchanged from the original single-stream implementation.
    """
    rng = random.Random(seed)
    neg_rng = random.Random(f"{seed}:labelled-negatives")
    positives = defaultdict(set)
    hard = defaultdict(list)
    for i, j in pos:
        positives[i].add(j)
    for i, j in neg:
        hard[i].append(j)
    left = sorted(positives)
    for _ in range(steps):
        ix = rng.sample(left, size)
        iy = [rng.choice(sorted(positives[i])) for i in ix]
        if arm == "hard":
            iy += [neg_rng.choice(hard[i]) for i in ix if hard.get(i)]
        yield ix, sorted(set(iy)), positives


def run(args):
    if args.device == "cuda":
        # Required by cuBLAS for deterministic kernels; must precede CUDA init.
        os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    import torch
    import transformers
    from torch.nn import functional as F
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(4)
    torch.manual_seed(args.seed)
    # Some images (for example NGC PyTorch) enable TF32 by default; keep IEEE
    # float32 matmuls so CPU and GPU arms compute the same function.
    torch.set_float32_matmul_precision("highest")
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cudnn.benchmark = False
    torch.use_deterministic_algorithms(True, warn_only=True)
    device = torch.device(args.device)
    if device.type == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable")
    a, b, pos, neg, gold, report = load(args.archive)
    print(report, flush=True)
    if args.arm == "audit":
        return
    if args.out.exists():
        raise FileExistsError(args.out)
    args.out.mkdir(parents=True)
    cuda = device.type == "cuda"

    def clock():
        if cuda:
            torch.cuda.synchronize()
        return time.perf_counter()

    def peak():
        if not cuda:
            return {}
        out = dict(
            allocated_bytes=torch.cuda.max_memory_allocated(),
            reserved_bytes=torch.cuda.max_memory_reserved(),
        )
        torch.cuda.reset_peak_memory_stats()
        return out

    started = clock()
    tok = AutoTokenizer.from_pretrained(args.model, local_files_only=True)
    model = AutoModel.from_pretrained(args.model, local_files_only=True).to(device)
    timing = dict(model_load_seconds=clock() - started)
    memory = dict(load=peak())

    def enc(text):
        batch = tok(
            text, padding=True, truncation=True, max_length=48, return_tensors="pt"
        ).to(device)
        z = model(**batch).last_hidden_state
        w = batch.attention_mask[..., None]
        return F.normalize((z * w).sum(1) / w.sum(1), dim=-1)

    @torch.no_grad()
    def evaluate():
        model.eval()

        def many(text):
            return torch.cat([enc(text[i : i + 64]) for i in range(0, len(text), 64)])

        x = many([a[i] for i, j in gold])
        y = many(b)
        s = (x @ y.T).round(decimals=6)
        if not torch.isfinite(s).all():
            raise ValueError("nonfinite scores")
        # adverse tie breaking on the designated positive
        ranks = (
            s
            >= s[
                torch.arange(len(gold), device=device),
                torch.tensor([j for i, j in gold], device=device),
            ][:, None]
        ).sum(1)
        return {k: int((ranks <= k).sum()) for k in (1, 3, 5, 10, 50)}

    trained = args.arm != "frozen"
    report.update(
        arm=args.arm,
        seed=args.seed,
        device=str(device),
        torch=torch.__version__,
        # The frozen arm performs no updates whatever --steps says.
        steps=args.steps if trained else 0,
        environment=dict(
            python=platform.python_version(),
            transformers=transformers.__version__,
            cuda=torch.version.cuda,
            cudnn=torch.backends.cudnn.version() if cuda else None,
            gpu=torch.cuda.get_device_name(device) if cuda else None,
            gpu_total_bytes=(
                torch.cuda.get_device_properties(device).total_memory if cuda else None
            ),
            float32_matmul_precision=torch.get_float32_matmul_precision(),
            deterministic_algorithms=torch.are_deterministic_algorithms_enabled(),
            cublas_workspace_config=os.environ.get("CUBLAS_WORKSPACE_CONFIG"),
            benchmark_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        ),
    )
    if trained:
        started = clock()
        model.train()
        optim = torch.optim.AdamW(model.parameters(), lr=2e-5)
        for ix, iy, positives in batches(pos, neg, args.arm, args.seed, args.steps):
            if args.arm == "dropout":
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
        report["last_loss"] = loss.item()
        timing["train_seconds"] = clock() - started
        memory["train"] = peak()
        model.save_pretrained(args.out / "encoder", safe_serialization=True)
        tok.save_pretrained(args.out / "encoder")
        report["encoder_sha256"] = hashlib.sha256(
            (args.out / "encoder" / "model.safetensors").read_bytes()
        ).hexdigest()
    started = clock()
    report["hits"] = evaluate()
    timing["eval_seconds"] = clock() - started
    memory["eval"] = peak()
    report.update(timing=timing, peak_gpu_memory=memory if cuda else None)
    print(report, flush=True)
    (args.out / "metrics.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--archive", type=Path, default=Path("wdc.zip"))
    p.add_argument("--model", default="mini")
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument(
        "--arm", choices=["audit", "frozen", "sc", "hard", "dropout"], default="audit"
    )
    p.add_argument("--seed", type=int, default=41)
    p.add_argument("--steps", type=int, default=32)
    p.add_argument("--out", type=Path, default=Path("run"))
    args = p.parse_args()
    if not 1 <= args.steps <= 1000:
        p.error("steps outside supported range")
    if args.arm == "audit":
        print(load(args.archive)[-1])
    else:
        run(args)
