"""Aggregate a replay run (private.jsonl) into paired, employer-level comparisons.

Seeds are averaged within employer first. Differences are paired by employer and reported with a
percentile bootstrap over employers (small n: treat as feasibility, not significance).
Outputs aggregates only. No URLs, page text or employer identifiers are written.
"""

import argparse
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

METRICS = {"collected": lambda x: x["yield_count"], "direct": lambda x: x["direct"]["yield_count"], "combined": lambda x: x["combined"]["yield_count"]}
PAIRS = [("J+R", "E+R"), ("J", "E"), ("J+R", "J"), ("E+R", "E"), ("J-run", "J"), ("J-run", "R"), ("J+R", "R"), ("E+R", "R"), ("E", "H"), ("J", "H")]


def signflip(diffs):
    """Exact two-sided sign-flip permutation p-value for the mean paired difference (zeros kept)."""
    from itertools import product

    d = [x for x in diffs if x != 0]
    if not d:
        return 1.0
    if len(d) > 20:
        return None
    obs = abs(sum(d))
    hits = sum(abs(sum(s * x for s, x in zip(signs, d))) >= obs - 1e-12 for signs in product((1, -1), repeat=len(d)))
    return hits / 2 ** len(d)


def boot(diffs, n=4000, seed=7):
    rng = random.Random(seed)
    stats = sorted(mean(rng.choices(diffs, k=len(diffs))) for _ in range(n))
    return stats[int(0.025 * n)], stats[int(0.975 * n) - 1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--graph", type=Path, help="frozen graph, for class balance and per-employer tables")
    a = p.parse_args()
    logs = [json.loads(line) for line in (a.run / "private.jsonl").read_text().splitlines()]
    # per (arm, budget, group) -> list over seeds
    cell = defaultdict(list)
    for x in logs:
        cell[(x["arm"], x["budget"], x["group"])].append(x)
    groups = sorted({k[2] for k in cell})
    arms = sorted({k[0] for k in cell})
    budgets = sorted({k[1] for k in cell})
    missing = sorted({x.get("missing", "stop") for x in logs})
    informative = sorted({g for (arm, b, g), xs in cell.items() if any(x["yield_count"] for x in xs)})
    out = dict(n_groups=len(groups), arms=arms, budgets=budgets, missing=missing,
               informative_employers=len(informative), per_arm={}, paired={}, stops={}, sensitivity={})
    for arm in arms:
        for b in budgets:
            row = {}
            for name, f in METRICS.items():
                per = [mean(f(x) for x in cell[(arm, b, g)]) for g in groups if (arm, b, g) in cell]
                row[name] = dict(mean=mean(per), employers_with_any=sum(v > 0 for v in per), n=len(per))
            xs = [x for g in groups for x in cell.get((arm, b, g), [])]
            row["stops"] = dict(Counter(x["stop"] for x in xs))
            row["requests_mean"] = mean(x["requests"] for x in xs)
            row["bytes_mean"] = mean(x["size"] for x in xs)
            row["fallback_runs"] = sum(x["direct_fallback"] for x in xs)
            row["hub_missing_runs"] = sum(x["hub_missing"] for x in xs)
            row["observed_rows"] = sum(x["observed"] for x in xs)
            row["misses"] = sum(x.get("misses", 0) for x in xs)
            row["runs_with_miss"] = sum(x.get("misses", 0) > 0 for x in xs)
            row["successor_misses"] = sum(x["direct"].get("misses", 0) + x["combined"].get("misses", 0) for x in xs)
            if "direct_pos" in xs[0]:
                row["class_balance"] = {k: sum(x[k] for x in xs) for k in (
                    "direct_pos", "direct_neg", "direct_unknown", "hub_pos", "hub_neg", "hub_unknown")}
            for key in ("rank_ap_direct", "rank_ap_useful"):
                vals = [mean(x[key] for x in cell[(arm, b, g)]) for g in groups
                        if (arm, b, g) in cell and cell[(arm, b, g)][0].get(key) is not None]
                if vals:
                    row[key] = dict(mean=mean(vals), n=len(vals))
            first = [next((i + 1 for i, t in enumerate(x["trace"]) if t.get("reward", 0) > 0), None) for x in xs if x["yield_count"] > 0]
            row["first_discovery_step_mean"] = mean(first) if first else None
            out["per_arm"][f"{arm}@{b}"] = row
    metrics = dict(METRICS)
    if any(x.get("rank_ap_direct") is not None for x in logs):
        metrics["rank_ap_direct"] = lambda x: x["rank_ap_direct"]
        metrics["rank_ap_useful"] = lambda x: x["rank_ap_useful"]
    for left, right in PAIRS:
        for b in budgets:
            for name, f in metrics.items():
                d = []
                for g in groups:
                    if (left, b, g) in cell and (right, b, g) in cell:
                        if name.startswith("rank") and cell[(left, b, g)][0].get(name) is None:
                            continue
                        d.append(mean(f(x) for x in cell[(left, b, g)]) - mean(f(x) for x in cell[(right, b, g)]))
                if len(d) >= 2:
                    lo, hi = boot(d)
                    out["paired"][f"{left} - {right} @{b} {name}"] = dict(
                        mean_diff=mean(d), ci95=[lo, hi], n=len(d), wins=sum(v > 0 for v in d),
                        losses=sum(v < 0 for v in d), p_signflip=signflip(d))
    # matched-row sensitivity: restrict to employers where every compared arm trained a direct model
    for b in [x for x in budgets if x == 10]:
        ok = [g for g in groups if all(not any(x["direct_fallback"] for x in cell.get((arm, b, g), [])) for arm in ("J+R", "E+R") if (arm, b, g) in cell)]
        out["sensitivity"][f"employers_without_fallback@{b}"] = ok and len(ok)
    if a.graph:
        sites = {x["group"]: x for x in json.loads(a.graph.read_text())}
        ids = {g: f"E{i + 1:02d}" for i, g in enumerate(sites)}
        bal = {}
        for arm in arms:
            for b in (10,):
                pos = neg = unk = single = 0
                for g in groups:
                    for x in cell.get((arm, b, g), []):
                        p_ = n_ = 0
                        for t in x["trace"][1:]:
                            page = sites[g]["pages"].get(t["selected"])
                            if page is None:
                                continue
                            if page["targets"]:
                                p_ += 1
                            elif page["state"] == "ok":
                                n_ += 1
                            else:
                                unk += 1
                        pos += p_; neg += n_
                runs = [x for g in groups for x in cell.get((arm, b, g), [])]
                bal[f"{arm}@{b}"] = dict(direct_positive_rows=pos, direct_negative_rows=neg, unknown_rows=unk, runs=len(runs))
        out["class_balance"] = bal
        per = {}
        for g in groups:
            row = {}
            for arm in arms:
                for b in budgets:
                    xs = cell.get((arm, b, g), [])
                    if xs:
                        row[f"{arm}@{b}"] = dict(yield_mean=mean(x["yield_count"] for x in xs), requests_mean=mean(x["requests"] for x in xs), stops=dict(Counter(x["stop"] for x in xs)))
            per[ids[g]] = dict(opportunities=len({k for p_ in sites[g]["pages"].values() for k in p_["targets"]}), arms=row)
        out["per_employer"] = {k: v for k, v in per.items() if v["opportunities"] > 0}
    a.out.write_text(json.dumps(out, indent=2, default=float) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "per_arm"}, indent=1, default=float)[:6000])


if __name__ == "__main__":
    main()
