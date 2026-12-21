"""Aggregate-only validation of a frozen graph. Prints no URLs, text or employer identifiers."""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import mean, median


def depths(site):
    seen, frontier, d = {site["root"]: 0}, [site["root"]], 0
    while frontier:
        d += 1
        nxt = []
        for u in frontier:
            for x in site["pages"].get(u, {}).get("links", []):
                if x["url"] not in seen:
                    seen[x["url"]] = d
                    nxt.append(x["url"])
        frontier = nxt
    return seen


def main(path):
    raw = Path(path).read_bytes()
    sites = json.loads(raw)
    out = dict(graph_sha256=hashlib.sha256(raw).hexdigest(), sites=[])
    for i, s in enumerate(sites):
        pages = s["pages"]
        st = Counter(p["state"] for p in pages.values())
        link_urls = {x["url"] for p in pages.values() for x in p["links"]}
        captured = sum(u in pages for u in link_urls)
        root_links = {x["url"] for x in pages[s["root"]]["links"]}
        d = depths(s)
        tpages = [u for u, p in pages.items() if p["targets"]]
        keys = [k for p in pages.values() for k in p["targets"]]
        out["sites"].append(dict(
            id=f"E{i + 1:02d}", pages=len(pages), states=dict(st),
            requests=sum(p["requests"] for p in pages.values()), bytes=sum(p["bytes"] for p in pages.values()),
            unique_links=len(link_urls), links_captured=captured, root_outlinks=len(root_links),
            root_outlinks_captured=sum(u in pages for u in root_links),
            hosts=len(s["hosts"]) if "hosts" in s else None, pages_with_targets=len(tpages),
            unique_opportunities=len(set(keys)), target_refs=len(keys),
            target_depths=sorted(Counter(d.get(u, -1) for u in tpages).items()),
            max_reached_depth=max(d.values()), redact_terms=len(s.get("redact", [])),
        ))
    t = out["sites"]
    out["totals"] = dict(
        employers=len(t), pages=sum(x["pages"] for x in t), requests=sum(x["requests"] for x in t),
        bytes=sum(x["bytes"] for x in t), employers_with_targets=sum(x["unique_opportunities"] > 0 for x in t),
        unique_opportunities=sum(x["unique_opportunities"] for x in t),
        median_link_capture_rate=median(x["links_captured"] / max(x["unique_links"], 1) for x in t),
        mean_root_outlink_capture=mean(x["root_outlinks_captured"] / max(x["root_outlinks"], 1) for x in t),
    )
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
