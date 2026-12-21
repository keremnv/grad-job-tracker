"""Pilot B driver: rebuild the graph, replay every arm, capture what any policy selected but the
graph lacked, and repeat until nothing new is selected or the request caps are reached.

All output is PRIVATE (inside --captures). Each round runs, in order: annotate.py, build_manifest.py,
snapshots.py and validate_graph.py for every employer set, replay.py with --missing skip and stop,
misses.py and capture_more.py. The Jev answers accumulate in one decision cache, so repeated
pages cost nothing and the final replay is deterministic for a fixed cache. The Jev key, base URL
and model come from the environment (TYPESAFE_API_KEY, JEVCRAWL_BASE_URL); --spend-key names the
file holding the OpenRouter key used only to read the key's usage for the hard spend stop.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run(*cmd, out=None):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    with open(out, "w") if out else open(os.devnull, "w") as sink:
        subprocess.run([sys.executable, *map(str, cmd)], check=True, cwd=HERE, stdout=sink if out else None)


def key_usage(path):
    key = Path(path).read_text().strip()
    req = urllib.request.Request("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"})
    return float(json.load(urllib.request.urlopen(req, timeout=20))["data"]["usage"])


def own_spend(root):
    """Provider-reported cost of this experiment's own Jev calls (every jev_calls.jsonl under root).
    The key's usage counter is shared with other projects, so it is reported but does not stop us."""
    total = 0.0
    for f in Path(root).rglob("jev_calls.jsonl"):
        for line in f.read_text().splitlines():
            total += float((json.loads(line).get("usage") or {}).get("cost") or 0)
    return total


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--captures", type=Path, required=True)
    p.add_argument("--sets", required=True, help="name=employers.json,... (the first is primary)")
    p.add_argument("--mini", type=Path, required=True)
    p.add_argument("--rounds", type=int, default=8)
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--scope", type=Path)
    p.add_argument("--max-total", type=int, default=400)
    p.add_argument("--jev-cache", type=Path, help="persistent decision cache; enables J arms")
    p.add_argument("--model")
    p.add_argument("--price", type=float)
    p.add_argument("--jev-usd", type=float, default=0.3, help="estimate cap per replay invocation")
    p.add_argument("--spend-key", type=Path)
    p.add_argument("--spend-start", type=float)
    p.add_argument("--spend-stop", type=float, default=0.8)
    p.add_argument("--capture", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--arms", help="passed to replay.py (default: every arm)")
    p.add_argument("--tag", default="", help="suffix for round folders, so closures with other caches stay apart")
    a = p.parse_args()
    pb = a.captures
    sets = dict(x.split("=", 1) for x in a.sets.split(","))
    for r in range(a.start, a.start + a.rounds):
        rd = pb / "rounds" / f"r{r:02d}{a.tag}"
        rd.mkdir(parents=True, exist_ok=False)
        run("annotate.py", "--captures", pb, "--overrides", pb / "overrides.json", out=rd / "annotate.txt")
        logs = []
        for name, employers in sets.items():
            man, graph = pb / f"manifest_{name}.json", pb / f"graph_{name}.json"
            run("build_manifest.py", "--captures", pb, "--employers", employers, "--out", man)
            run("snapshots.py", man, out=graph)
            run("validate_graph.py", graph, out=rd / f"validation_{name}.json")
            for missing in ("skip", "stop"):
                out = rd / f"{name}-{missing}"
                cmd = ["replay.py", "--graph", graph, "--mini", a.mini, "--out", out, "--missing", missing]
                if a.arms:
                    cmd += ["--arms", a.arms]
                if a.jev_cache:
                    cmd += ["--model", a.model, "--price", a.price, "--jev-usd", a.jev_usd]
                    if a.jev_cache.exists():
                        cmd += ["--jev-cache", a.jev_cache]
                run(*cmd, out=rd / f"{name}-{missing}.txt")
                if a.jev_cache:
                    shutil.copyfile(out / "decisions.sqlite", a.jev_cache)
                    spent = own_spend(pb)
                    shared = key_usage(a.spend_key) - a.spend_start if a.spend_key else float("nan")
                    print(f"own Jev cost ${spent:.4f}; shared key usage since start ${shared:.4f}", flush=True)
                    (rd / "spend.txt").open("a").write(f"{name}-{missing} own={spent:.6f} key={shared:.6f}\n")
                    if spent > a.spend_stop:
                        sys.exit(f"spend stop reached (${spent:.4f})")
                logs.append(out / "private.jsonl")
        run("misses.py", *logs, out=rd / "want.json")
        want = json.loads((rd / "want.json").read_text())
        print("round", r, "misses", {g: len(v) for g, v in want.items()}, flush=True)
        if not any(want.values()) or not a.capture:
            break
        cmd = ["capture_more.py", "--captures", pb, "--want", rd / "want.json", "--batch", f"r{r:02d}{a.tag}",
               "--max-total", a.max_total]
        if a.scope:
            cmd += ["--scope", a.scope]
        run(*cmd, out=rd / "capture.txt")
        report = json.loads((pb / "capture_more_log.jsonl").read_text().splitlines()[-1])["report"]
        print("captured", {g: v["wanted"] - v["skipped_for_cap"] for g, v in report.items()}, flush=True)
        if all(v["wanted"] == v["skipped_for_cap"] for v in report.values()):
            break


if __name__ == "__main__":
    main()
