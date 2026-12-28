"""Local CPU pilot. python train.py histories.json model_directory seed"""

import copy
import json
import random
import sys
import time
from collections import Counter

import torch
import torch.nn.functional as F
from transformers import AutoModel, AutoTokenizer

torch.set_num_threads(4)
data = json.load(open(sys.argv[1]))
seeds = list(map(int, sys.argv[3:]))
start = time.time()
model = AutoModel.from_pretrained(
    sys.argv[2], local_files_only=True, attn_implementation="eager"
).eval()
tok = AutoTokenizer.from_pretrained(sys.argv[2], local_files_only=True)


def rep(r):
    return r[2], r[3] or ""


records = sorted({rep(r) for k, h in data for r in h})
idx = {v: i for i, v in enumerate(records)}


def index(r):
    return idx[rep(r)]


inputs = tok(
    ["title: " + t + " ; location: " + l for t, l in records],
    padding=True,
    truncation=True,
    max_length=48,
    return_tensors="pt",
)
mask = inputs.attention_mask
locid = tok.convert_tokens_to_ids("location")
sep = (inputs.input_ids == locid).long().argmax(1)
tags = torch.stack(
    [
        mask,
        mask * (torch.arange(mask.size(1))[None, :] < sep[:, None]),
        mask * (torch.arange(mask.size(1))[None, :] >= sep[:, None]),
    ],
    1,
).float()
prefix = []


@torch.no_grad()
def cache():
    for i in range(0, len(records), 64):
        result = model(
            **{k: v[i : i + 64] for k, v in inputs.items()}, output_hidden_states=True
        )
        prefix.append(result.hidden_states[-2])
    return torch.cat(prefix)


x = cache()
print("cached", x.shape, time.time() - start, flush=True)
original = model.encoder.layer[-1]


def encode(layer, ids, aug=False):
    width = int(mask[ids].sum(1).max())
    m = mask[ids, :width]
    z = x[ids, :width]
    w = tags[ids, :, :width]
    if aug:
        z = F.dropout(z, p=0.12)
    z = layer(z, attention_mask=(1.0 - m[:, None, None, :]) * -1e4)[0]
    return F.normalize(w @ z / w.sum(-1, keepdim=True).clamp(min=1), dim=-1)


@torch.no_grad()
def embed(layer, ids):
    layer.eval()
    return torch.cat(
        [encode(layer, ids[j : j + 64])[:, 0] for j in range(0, len(ids), 64)]
    )


base = embed(original, list(range(len(records))))
queries = []
for k, h in data:
    for a, b in zip(h, h[1:]):
        if a[2] != b[2]:
            assert a[0] < b[0]
            queries.append((k, b))
            break
counts = Counter(b[1] for k, b in queries)
fold = {c: i % 5 for i, (c, n) in enumerate(counts.most_common())}
print("query counts", Counter(fold[q[1]] for k, q in queries), flush=True)
for seed in seeds:
    scores = {}
    for f in range(5):
        test = {c for c in fold if fold[c] == f}
        train = [h for k, h in data if not any(r[1] in test for r in h)]
        pairs = [
            (index(h[0]), index(h[-1])) for h in train if index(h[0]) != index(h[-1])
        ]
        singles = sorted({index(h[0]) for h in train})
        ev = sorted({index(r) for k, h in data for r in h if r[1] in test})
        for arm in ["sc", "ucl"]:
            torch.manual_seed(seed + f)
            rng = random.Random(seed + f)
            layer = copy.deepcopy(original).train()
            optimizer = torch.optim.AdamW(layer.parameters(), lr=4e-5)
            losses = []
            items = pairs if arm == "sc" else [(a, a) for a in singles]
            for step in range(32):
                batch = rng.sample(items, 32)
                ids = [a for a, b in batch] + [b for a, b in batch]
                labels = (torch.arange(64) + 32) % 64
                z = encode(layer, ids, arm == "ucl")
                sim = z[:, 0] @ z[:, 0].T
                if arm == "ucl":
                    # Adaptive blend: use local signals more when title and location agree.
                    t = z[:, 1] @ z[:, 1].T
                    l = z[:, 2] @ z[:, 2].T
                    weight = 0.5 * (1 - (t - l).abs() / 2).detach()
                    sim = (1 - weight) * sim + weight * (0.7 * t + 0.3 * l)
                    temp = 0.085 - 0.045 * step / 31
                else:
                    temp = 0.05
                block = torch.eye(64, dtype=torch.bool)
                for i in range(32):
                    for j in range(i):
                        if set(batch[i]) & set(batch[j]):
                            for a in (i, i + 32):
                                for b in (j, j + 32):
                                    block[a, b] = block[b, a] = True
                logits = sim.masked_fill(block, -1e4) / temp
                loss = F.cross_entropy(logits, labels)
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
                losses.append(loss.item())
            vectors = base.clone()
            vectors[ev] = embed(layer, ev)
            scores[f, arm] = vectors
            print(
                f,
                arm,
                len(items),
                round(sum(losses) / 32, 4),
                round(time.time() - start, 1),
                flush=True,
            )
    torch.save((base, scores, idx, fold), f"emb-{seed}.pt")
