"""Collect pages that any arm or successor selected but the frozen graph lacks (private output).

Reads replay private.jsonl files and prints {"group": [url, ...]}. Order is fair across policies:
smaller budget first, then earlier step in the trajectory, so when an employer's request cap binds
every arm and successor has had its earliest misses captured before anyone's later ones.
Feeds capture_more.py, so every page any policy chooses can be captured ("closure").
"""

import json
import sys
from collections import defaultdict


def misses(paths):
    best = defaultdict(dict)
    for path in paths:
        for line in open(path):
            log = json.loads(line)
            for run in (log, log.get("direct") or {}, log.get("combined") or {}):
                for step, t in enumerate(run.get("trace", [])):
                    if t.get("state") == "uncaptured":
                        rank = (log["budget"], step)
                        old = best[log["group"]].get(t["selected"])
                        if old is None or rank < old:
                            best[log["group"]][t["selected"]] = rank
    return {g: sorted(v, key=lambda u: v[u]) for g, v in best.items()}


if __name__ == "__main__":
    found = misses(sys.argv[1:])
    print(json.dumps(found))
    print({g: len(v) for g, v in found.items()}, file=sys.stderr)
