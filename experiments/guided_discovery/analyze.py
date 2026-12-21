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


def boot(diffs, n=4000, seed=7):
    rng = random.Random(seed)
    stats = sorted(mean(rng.choices(diffs, k=len(diffs))) for _ in range(n))
    return stats[int(0.025 * n)], stats[int(0.975 * n) - 1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    logs = [json.loads(line) for line in (a.run / "private.jsonl").read_text().splitlines()]
    # per (arm, budget, group) -> list over seeds
    cell = defaultdict(list)
    for x in logs:
        cell[(x["arm"], x["budget"], x["group"])].append(x)
    groups = sorted({k[2] for k in cell})
    arms = sorted({k[0] for k in cell})
    out = dict(n_groups=len(groups), arms=arms, per_arm={}, paired={}, stops={}, sensitivity={})
    for arm in arms:
        for b in (5, 10, 20):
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
            first = [next((i + 1 for i, t in enumerate(x["trace"]) if t.get("reward", 0) > 0), None) for x in xs if x["yield_count"] > 0]
            row["first_discovery_step_mean"] = mean(first) if first else None
            out["per_arm"][f"{arm}@{b}"] = row
    for left, right in PAIRS:
        for b in (5, 10, 20):
            for name, f in METRICS.items():
                d = []
                for g in groups:
                    if (left, b, g) in cell and (right, b, g) in cell:
                        d.append(mean(f(x) for x in cell[(left, b, g)]) - mean(f(x) for x in cell[(right, b, g)]))
                if len(d) >= 2:
                    lo, hi = boot(d)
                    out["paired"][f"{left} - {right} @{b} {name}"] = dict(mean_diff=mean(d), ci95=[lo, hi], n=len(d), wins=sum(v > 0 for v in d), losses=sum(v < 0 for v in d))
    # matched-row sensitivity: restrict to employers where every compared arm trained a direct model
    for b in (10,):
        ok = [g for g in groups if all(not any(x["direct_fallback"] for x in cell.get((arm, b, g), [])) for arm in ("J+R", "E+R") if (arm, b, g) in cell)]
        out["sensitivity"][f"employers_without_fallback@{b}"] = ok and len(ok)
    a.out.write_text(json.dumps(out, indent=2, default=float) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "per_arm"}, indent=1, default=float)[:6000])


if __name__ == "__main__":
    main()
