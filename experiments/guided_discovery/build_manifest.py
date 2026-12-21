"""Assemble the private manifest (input to snapshots.py) from annotated captures."""

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--captures", type=Path, required=True)
    p.add_argument("--employers", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    wanted = [e["group"] for e in json.loads(a.employers.read_text())]
    sites = []
    for group in wanted:
        site = json.loads((a.captures / "captures" / group / "annotated.json").read_text())
        hosts = set(site["hosts"])
        records = []
        for r in site["records"]:
            final = r["final"] if urlsplit(r["final"]).hostname in hosts else r["url"]
            rec = dict(url=r["url"], final=final, state=r["state"], requests=r["requests"],
                       bytes=r["bytes"], targets=r["targets"])
            if r["state"] != "failed":
                rec.update(file=r["file"], sha256=r["sha256"])
            records.append(rec)
        sites.append(dict(group=group, root=site["root"], hosts=sorted(hosts), prefixes=site["prefixes"],
                          known=[], redact=site["redact"], records=records))
    a.out.write_text(json.dumps(sites))
    print(len(sites), "sites", sum(len(s["records"]) for s in sites), "records")


if __name__ == "__main__":
    main()
