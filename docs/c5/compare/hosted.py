"""Frozen hosted embedding models through OpenRouter, with a hard budget.

Sends only public WDC-B titles (deduplicated), caches every returned vector,
and scores with the same cosine, rounding and ranks as the local encoders.
Full titles are sent; providers apply their own limits. Usage:

OPENROUTER_API_KEY=... python hosted.py ARCHIVE CACHE OUTDIR --cap-usd 0.25 MODEL ...
"""

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import all_ranks, load, save

API = "https://openrouter.ai/api/v1"
BATCH = 64


def post(path, body, key):
    req = urllib.request.Request(
        API + path,
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            detail = e.read()[:300].decode(errors="replace")
            if e.code in (408, 429, 500, 502, 503, 504) and attempt < 5:
                time.sleep(2**attempt * 3)
                continue
            raise RuntimeError(f"HTTP {e.code}: {detail}") from None
        except urllib.error.URLError:
            if attempt < 5:
                time.sleep(2**attempt * 3)
                continue
            raise


def prices():
    with urllib.request.urlopen(API + "/embeddings/models", timeout=60) as r:
        data = json.loads(r.read())["data"]
    return {m["id"]: float(m["pricing"]["prompt"]) for m in data}


def embed(model, texts, cache, key, budget):
    """Embed texts (cached by position); returns vectors and spend record."""
    cache.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(json.dumps(texts).encode()).hexdigest()
    meta_path = cache / "meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    if meta.get("texts_sha256") not in (None, digest):
        raise ValueError(f"{model}: cache built for other texts")
    meta.update(model=model, texts_sha256=digest, n_texts=len(texts))
    meta.setdefault("calls", [])
    parts = sorted(cache.glob("part-*.npy"))
    done = {int(p.stem.split("-")[1]) for p in parts}
    for start in range(0, len(texts), BATCH):
        if start in done:
            continue
        chunk = texts[start : start + BATCH]
        if budget["spent"] + budget["next_estimate"](chunk) > budget["cap"]:
            raise RuntimeError(f"budget cap reached before {model} batch {start}")
        r = post(
            "/embeddings", dict(model=model, input=chunk, encoding_format="float"), key
        )
        rows = sorted(r["data"], key=lambda x: x["index"])
        if len(rows) != len(chunk):
            raise ValueError(f"{model}: {len(rows)} vectors for {len(chunk)} inputs")
        usage = r.get("usage") or {}
        cost = usage.get("cost")
        if cost is None:
            cost = usage.get("prompt_tokens", 0) * budget["price"]
        budget["spent"] += float(cost)
        meta["calls"].append(
            dict(
                start=start,
                n=len(chunk),
                provider=r.get("provider"),
                served_model=r.get("model"),
                prompt_tokens=usage.get("prompt_tokens"),
                cost=cost,
            )
        )
        np.save(
            cache / f"part-{start:06d}.npy",
            np.asarray([x["embedding"] for x in rows], dtype=np.float32),
        )
        meta_path.write_text(json.dumps(meta, indent=1))
    vec = np.concatenate([np.load(p) for p in sorted(cache.glob("part-*.npy"))])
    assert len(vec) == len(texts)
    meta["dims"] = int(vec.shape[1])
    meta["vectors_sha256"] = hashlib.sha256(vec.tobytes()).hexdigest()
    meta_path.write_text(json.dumps(meta, indent=1))
    return vec, meta


def main():
    p = argparse.ArgumentParser()
    p.add_argument("archive")
    p.add_argument("cache", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("models", nargs="+")
    p.add_argument("--cap-usd", type=float, required=True)
    p.add_argument(
        "--estimate-tokens",
        type=float,
        default=2.0,
        help="assumed provider tokens per character / 4 (safety factor)",
    )
    args = p.parse_args()
    key = os.environ["OPENROUTER_API_KEY"]
    d = load(args.archive)
    a, b, gold, dev = d["a"], d["b"], d["gold"], d["dev"]
    queries = [a[i] for i, j in gold] + [a[i] for i, ps, ns in dev]
    texts = sorted(set(b) | set(queries))
    pos = {t: n for n, t in enumerate(texts)}
    table = prices()
    budget = dict(spent=0.0, cap=args.cap_usd)
    for model in args.models:
        price = table[model]
        budget["price"] = price
        budget["next_estimate"] = lambda chunk, price=price: (
            sum(len(t) for t in chunk) / 4 * args.estimate_tokens * price
        )
        before = budget["spent"]
        started = time.perf_counter()
        vec, meta = embed(
            model, texts, args.cache / model.replace("/", "__"), key, budget
        )
        vec = vec / np.linalg.norm(vec, axis=1, keepdims=True)

        def m(ts):
            return vec[[pos[t] for t in ts]]

        y = m(b)
        test = np.round(m([a[i] for i, j in gold]) @ y.T, 6).astype(np.float32)
        devs = np.round(m([a[i] for i, ps, ns in dev]) @ y.T, 6).astype(np.float32)
        providers = sorted({str(c.get("provider")) for c in meta["calls"]})
        rec = save(
            args.out,
            "hosted-" + model.replace("/", "__"),
            dict(
                system=f"hosted {model}",
                family="frozen_hosted",
                model=model,
                providers=providers,
                dims=meta["dims"],
                unique_texts=len(texts),
                prompt_tokens=sum(c.get("prompt_tokens") or 0 for c in meta["calls"]),
                cost_usd=round(sum(float(c["cost"]) for c in meta["calls"]), 6),
                vectors_sha256=meta["vectors_sha256"],
                seconds=round(time.perf_counter() - started, 1),
                **all_ranks(test, devs, d),
            ),
            test,
        )
        print(
            model,
            "test",
            rec["test_hits"],
            "neutral",
            rec["test_neutral_hits"],
            "dev",
            rec["dev_hits"],
            f"tokens {rec['prompt_tokens']} cost ${rec['cost_usd']:.4f}",
            f"(run total ${budget['spent']:.4f}, this call ${budget['spent'] - before:.4f})",
            providers,
            flush=True,
        )


if __name__ == "__main__":
    main()
