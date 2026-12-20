"""Tables for the C5 system comparison.

Usage: python analyze.py ARCHIVE SYSTEMS_DIR CURVES_DIR BGE_DIR OUT_JSON

Partners for fused and union systems are chosen on the development split
(copy-neutral hits@10) among untrained systems, before their test scores are
combined. The learned partner is fixed in advance: hard, 32 updates.
"""

import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CUTOFFS, all_ranks, load
from lexical import rrf

SEEDS = (41, 42, 43)
LEXICAL = [
    "exact_norm",
    "trigram",
    "word_dice_norm",
    "bm25",
    "bm25_norm",
    "fusion",
    "fusion_norm",
]
FROZEN = [
    "minilm-l6",
    "minilm-l12",
    "bge-small",
    "e5-small",
    "gte-small",
    "mpnet-base",
    "bge-base",
]
HOSTED = [
    "openai__text-embedding-3-large",
    "mongodb__voyage-4-large",
    "cohere__embed-v4",
    "google__gemini-embedding-2",
]
ARMS = ["dropout", "sc", "sc_rand", "hard"]


def sign_p(w, l):
    n = w + l
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(w, l) + 1)) / 2**n)


def boot_ci(per_query, reps=2000, seed=7):
    """95% percentile interval of the summed per-query hit rate."""
    rng = np.random.default_rng(seed)
    x = np.asarray(per_query, dtype=float)
    idx = rng.integers(0, len(x), size=(reps, len(x)))
    s = x[idx].sum(1)
    return float(np.percentile(s, 2.5)), float(np.percentile(s, 97.5))


class System:
    """One system: a list of rank vectors (one per seed) per metric."""

    def __init__(self, label, family, test, neutral, dev=None, scores=None):
        self.label, self.family = label, family
        self.test, self.neutral, self.dev, self.scores = test, neutral, dev, scores

    def rate(self, k, metric="test"):
        runs = getattr(self, metric)
        return np.mean([np.asarray(r) <= k for r in runs], axis=0)

    def hits(self, metric="test"):
        return {k: round(float(self.rate(k, metric).sum()), 1) for k in CUTOFFS}

    def sd(self, metric="test"):
        runs = getattr(self, metric)
        if len(runs) < 2:
            return None
        return {
            k: round(
                float(np.std([(np.asarray(r) <= k).sum() for r in runs], ddof=1)), 1
            )
            for k in CUTOFFS
        }


def read(path):
    return json.loads(Path(path).read_text())


def collect(sysdir, sources):
    """sources: (directory, run-name, key prefix) for train.py outputs."""
    sysdir = Path(sysdir)
    out = {}

    def single(name, label, family, file):
        if not (sysdir / f"{file}.json").exists():
            return
        r = read(sysdir / f"{file}.json")
        npy = sysdir / f"{file}.test-scores.npy"
        out[name] = System(
            label,
            family,
            [r["test_ranks"]],
            [r["test_neutral_ranks"]],
            [r["dev_ranks"]] if r.get("dev_ranks") else None,
            [npy] if npy.exists() else None,
        )

    for n in LEXICAL:
        single(n, n, "lexical", n)
    for n in FROZEN:
        single(f"frozen:{n}", f"{n} frozen", "frozen", f"frozen-{n}-len48")
        single(
            f"frozen128:{n}",
            f"{n} frozen, 128 tokens",
            "frozen128",
            f"frozen-{n}-len128",
        )
    for n in HOSTED:
        single(f"hosted:{n}", f"{n.split('__')[1]} frozen", "hosted", f"hosted-{n}")
    for arm in ("dropout", "sc", "hard"):
        files = [sysdir / f"trained-cpu-minilm-{arm}-{s}" for s in SEEDS]
        if all(Path(f"{f}.json").exists() for f in files):
            rs = [read(f"{f}.json") for f in files]
            out[f"minilm:{arm}:32"] = System(
                f"MiniLM {arm}, 32 updates",
                "trained",
                [r["test_ranks"] for r in rs],
                [r["test_neutral_ranks"] for r in rs],
                scores=[Path(f"{f}.test-scores.npy") for f in files],
            )
    for directory, name, prefix in sources:
        runs = {}
        for f in sorted(Path(directory).glob(f"{name}-*.json")):
            r = read(f)
            for step, cp in r["checkpoints"].items():
                runs.setdefault((r["arm"], int(step)), {})[r["seed"]] = cp
        for (arm, step), by_seed in runs.items():
            seeds = sorted(by_seed)
            key = f"{prefix}:{arm}:{step}"
            sysobj = System(
                f"{prefix} {arm}, {step} updates",
                prefix,
                [by_seed[x]["test_ranks"] for x in seeds],
                [by_seed[x]["test_neutral_ranks"] for x in seeds],
            )
            sysobj.seeds = seeds
            sysobj.loss = [by_seed[x].get("last_loss") for x in seeds]
            sysobj.digests = {x: by_seed[x].get("encoder_sha256") for x in seeds}
            sysobj.train_seconds = [by_seed[x].get("train_seconds") for x in seeds]
            out[key] = sysobj
    return out


def compare(x, y, k, metric="test"):
    a, b = x.rate(k, metric), y.rate(k, metric)
    w, l = int((a > b).sum()), int((b > a).sum())
    return dict(k=k, better=w, worse=l, p=sign_p(w, l))


def fused_ranks(parts, d):
    s = sum(rrf(np.load(p)) for p in parts)
    return all_ranks(np.round(s, 6), None, d)


def union(parts, cap, gold):
    """Pilot union_with_ties: top-cap of each list with ties, scores > 0."""
    found, size = [], []
    mats = [np.load(p) for p in parts]
    for q, (i, j) in enumerate(gold):
        sel = set()
        for m in mats:
            row = m[q]
            cut = np.sort(row)[::-1][min(cap, len(row)) - 1]
            sel.update(np.nonzero((row > 0) & (row >= cut))[0].tolist())
        found.append(j in sel)
        size.append(len(sel))
    return dict(
        cap=cap, hits=int(sum(found)), mean_candidates=round(float(np.mean(size)), 2)
    )


def main(archive, sysdir, out_json, sources):
    d = load(archive)
    S = collect(sysdir, sources)
    res = {
        "systems": {},
        "selection": {},
        "paired": [],
        "fusion": [],
        "union": [],
        "unique": [],
    }
    for key, s in S.items():
        res["systems"][key] = dict(
            label=s.label,
            family=s.family,
            runs=len(s.test),
            test=s.hits("test"),
            test_sd=s.sd("test"),
            neutral=s.hits("neutral"),
            neutral_sd=s.sd("neutral"),
            dev=s.hits("dev") if s.dev else None,
            ci10=boot_ci(s.rate(10, "test")),
            ci10_neutral=boot_ci(s.rate(10, "neutral")),
            seeds=getattr(s, "seeds", None),
            loss=getattr(s, "loss", None),
            encoder_sha256=getattr(s, "digests", None),
            train_seconds=getattr(s, "train_seconds", None),
        )

    def best(prefix_keys):
        cands = [k for k in prefix_keys if k in S and S[k].dev]
        return max(
            cands, key=lambda k: (S[k].rate(10, "dev").sum(), S[k].rate(5, "dev").sum())
        )

    lex = best(LEXICAL)
    fro = best([f"frozen:{n}" for n in FROZEN])
    hos = (
        best([f"hosted:{n}" for n in HOSTED])
        if any(f"hosted:{n}" in S for n in HOSTED)
        else None
    )
    res["selection"] = dict(
        rule="highest development copy-neutral hits@10 (then @5)",
        lexical=lex,
        frozen_open=fro,
        hosted=hos,
    )

    pairs = [
        ("bm25_norm", "frozen:minilm-l6"),
        (lex, "frozen:minilm-l6"),
        (fro, "frozen:minilm-l6"),
        ("minilm:sc:32", lex),
        ("minilm:hard:32", lex),
        ("minilm:dropout:32", "frozen:minilm-l6"),
        ("minilm:hard:32", "minilm:sc:32"),
        ("minilm:sc_rand:32", "minilm:sc:32"),
        ("minilm:hard:32", "minilm:sc_rand:32"),
        (hos, "minilm:hard:32"),
        (hos, lex),
        ("bge-small:hard:32", "bge-small:sc:32"),
        ("bge-small:sc_rand:32", "bge-small:sc:32"),
        ("bge-small:hard:32", "bge-small:sc_rand:32"),
        ("bge-small:sc:32", "bge-small:frozen:0"),
        ("bge-small:hard:32", "minilm:hard:32"),
    ]
    for prefix in ("gpu-minilm", "gpu-bge", "cpu-bge"):
        for step in (32, 64, 128, 256, 512):
            pairs += [
                (f"{prefix}:hard:{step}", f"{prefix}:sc:{step}"),
                (f"{prefix}:sc_rand:{step}", f"{prefix}:sc:{step}"),
                (f"{prefix}:hard:{step}", f"{prefix}:sc_rand:{step}"),
                (f"{prefix}:sc:{step}", f"{prefix}:frozen:0"),
                (f"{prefix}:dropout:{step}", f"{prefix}:frozen:0"),
            ]
        for arm in ("sc", "hard", "sc_rand", "dropout"):
            pairs += [
                (f"{prefix}:{arm}:512", f"{prefix}:{arm}:32"),
                (f"{prefix}:{arm}:128", f"{prefix}:{arm}:32"),
            ]
    pairs += [
        ("gpu-bge:hard:32", "gpu-minilm:hard:32"),
        ("gpu-bge:hard:512", "gpu-minilm:hard:512"),
        ("gpu-minilm:hard:512", lex),
        ("gpu-minilm:sc:512", lex),
        (hos, "gpu-minilm:hard:512"),
        (hos, "gpu-bge:hard:512"),
    ]
    for x, y in dict.fromkeys(pairs):
        if x in S and y in S and x != y:
            for metric in ("test", "neutral"):
                for k in (1, 3, 5, 10, 50):
                    res["paired"].append(
                        dict(x=x, y=y, metric=metric, **compare(S[x], S[y], k, metric))
                    )

    learned = S.get("minilm:hard:32")
    combos = []
    if learned:
        combos.append(
            (
                f"{lex} + MiniLM hard",
                [lex, "minilm:hard:32"],
                [[S[lex].scores[0], p] for p in learned.scores],
            )
        )
    combos.append(
        (f"{lex} + {fro}", [lex, fro], [[S[lex].scores[0], S[fro].scores[0]]])
    )
    if hos:
        combos.append(
            (f"{lex} + {hos}", [lex, hos], [[S[lex].scores[0], S[hos].scores[0]]])
        )
        if learned:
            combos.append(
                (
                    f"{hos} + MiniLM hard",
                    [hos, "minilm:hard:32"],
                    [[S[hos].scores[0], p] for p in learned.scores],
                )
            )
    for label, keys, runs in combos:
        rk = [fused_ranks(parts, d) for parts in runs]
        sysobj = System(
            f"RRF {label}",
            "fusion",
            [r["test_ranks"] for r in rk],
            [r["test_neutral_ranks"] for r in rk],
        )
        S[f"fusion:{label}"] = sysobj
        entry = dict(
            label=label,
            parts=keys,
            runs=len(runs),
            test=sysobj.hits("test"),
            neutral=sysobj.hits("neutral"),
            ci10=boot_ci(sysobj.rate(10, "test")),
            versus_parts={
                k: [compare(sysobj, S[k], kk) for kk in (5, 10)] for k in keys
            },
        )
        res["fusion"].append(entry)
        for cap in (1, 3, 5, 10):
            u = [union(parts, cap, d["gold"]) for parts in runs]
            mean_c = float(np.mean([x["mean_candidates"] for x in u]))
            budget = max(1, int(round(mean_c)))
            res["union"].append(
                dict(
                    label=label,
                    cap=cap,
                    hits=round(np.mean([x["hits"] for x in u]), 1),
                    mean_candidates=round(mean_c, 2),
                    budget=budget,
                    parts_at_budget={
                        k: round(float(S[k].rate(budget).sum()), 1) for k in keys
                    },
                )
            )

    for x, y in [
        (lex, "minilm:hard:32"),
        (lex, hos),
        (hos, "minilm:hard:32"),
        (lex, fro),
    ]:
        if x in S and y in S:
            for k in (5, 10):
                a, b = S[x].rate(k), S[y].rate(k)
                # Expected counts over seed pairings; plain counts for single runs.
                res["unique"].append(
                    dict(
                        x=x,
                        y=y,
                        k=k,
                        only_x=round(float((a * (1 - b)).sum()), 1),
                        only_y=round(float((b * (1 - a)).sum()), 1),
                        both=round(float((a * b).sum()), 1),
                        neither=round(float(((1 - a) * (1 - b)).sum()), 1),
                    )
                )
    Path(out_json).write_text(json.dumps(res, indent=1))
    report(res)


def report(res):
    def row(key, v, metric):
        h, sd = v[metric], v.get(f"{metric}_sd")
        cells = [
            f"{h[str(k)] if str(k) in h else h[k]:g}"
            + (f" ±{(sd[str(k)] if str(k) in sd else sd[k]):g}" if sd else "")
            for k in CUTOFFS
        ]
        return f"| {v['label']} | {v['runs']} | " + " | ".join(cells) + " |"

    for metric in ("test", "neutral"):
        print(
            f"\n### {metric}\n| System | Runs | @1 | @3 | @5 | @10 | @50 |\n| --- | ---: | ---: | ---: | ---: | ---: | ---: |"
        )
        for key, v in res["systems"].items():
            print(row(key, v, metric))
    print("\n### dev (untrained only)")
    for key, v in res["systems"].items():
        if v["dev"]:
            print(f"  {v['label']:40s} {v['dev']}")
    print("\nselection:", res["selection"])
    print("\n### learning curves (benchmark metric mean hits; sd over seeds)")
    for key, v in res["systems"].items():
        if v["family"] in ("gpu-minilm", "gpu-bge", "cpu-bge"):
            t, sd = v["test"], v["test_sd"] or {}
            print(
                f"  {key:28s} seeds {v['seeds']}: "
                + "  ".join(
                    f"@{k} {t[k]:g}" + (f"±{sd[k]:g}" if sd else "")
                    for k in (1, 3, 5, 10, 50)
                )
            )
    print("\n### paired (benchmark metric, k=5/10)")
    for p in res["paired"]:
        if p["metric"] == "test" and p["k"] in (5, 10):
            print(
                f"  {p['x']} vs {p['y']} @{p['k']}: {p['better']}/{p['worse']} p={p['p']:.2g}"
            )
    print("\n### fusion")
    for f in res["fusion"]:
        print(
            f"  {f['label']}: test {f['test']} neutral {f['neutral']} ci10 {f['ci10']}"
        )
        for k, cs in f["versus_parts"].items():
            print(
                "     vs",
                k,
                "; ".join(
                    f"@{c['k']} {c['better']}/{c['worse']} p={c['p']:.2g}" for c in cs
                ),
            )
    print("\n### union with ties")
    for u in res["union"]:
        print(
            f"  {u['label']} cap {u['cap']}: hits {u['hits']} mean candidates {u['mean_candidates']}; parts at k={u['budget']}: {u['parts_at_budget']}"
        )
    print("\n### unique finds")
    for u in res["unique"]:
        print(
            f"  @{u['k']} {u['x']} only {u['only_x']} | {u['y']} only {u['only_y']} | both {u['both']} | neither {u['neither']}"
        )


if __name__ == "__main__":
    # python analyze.py ARCHIVE SYSTEMS OUT_JSON [DIR NAME PREFIX]...
    rest = sys.argv[4:]
    assert len(rest) % 3 == 0
    main(
        sys.argv[1],
        sys.argv[2],
        sys.argv[3],
        [tuple(rest[i : i + 3]) for i in range(0, len(rest), 3)],
    )
