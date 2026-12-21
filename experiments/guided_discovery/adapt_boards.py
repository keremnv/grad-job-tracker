"""Reviewed graph adapter: public ATS board JSON -> a rendered board page record.

The HTML importer cannot read JavaScript ATS boards. For approved tenants on Greenhouse, Ashby,
Workable and Lever this fetches the board's public listing endpoint ONCE and renders rows
(title, location, department, link to the posting) as a plain HTML board page. The actual single
request and its response bytes are charged to that page. Posting pages are not captured, so
following one still ends a run as uncaptured, and targets are credited on the board page, whose
rows are the visible evidence. Raw JSON is kept privately. Applied identically for every arm.
Output files belong in the private capture folder.
"""

import argparse
import hashlib
import html
import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from capture import UA

GH = re.compile(r"^(?:job-)?boards(?:\.eu)?\.greenhouse\.io$")


def board_endpoint(url):
    u = urlsplit(url)
    host, seg = (u.hostname or "").lower(), u.path.strip("/").split("/")[0]
    if not seg:
        return None
    if GH.match(host):
        return "greenhouse", f"https://boards-api.greenhouse.io/v1/boards/{seg}/jobs", seg
    if host == "jobs.ashbyhq.com":
        return "ashby", f"https://api.ashbyhq.com/posting-api/job-board/{seg}", seg
    if host == "apply.workable.com":
        return "workable", f"https://apply.workable.com/api/v1/widget/accounts/{seg}", seg
    if host in ("jobs.lever.co", "jobs.eu.lever.co"):
        return "lever", f"https://api.lever.co/v0/postings/{seg}?mode=json", seg
    return None


def rows(kind, data, board_url, tenant):
    out = []
    if kind == "greenhouse":
        for j in data.get("jobs", []):
            loc = (j.get("location") or {}).get("name", "")
            out.append((j["title"], loc, "", j["absolute_url"]))
    elif kind == "ashby":
        for j in data.get("jobs", []):
            out.append((j["title"], j.get("location", ""), j.get("department", "") or j.get("team", ""), j["jobUrl"]))
    elif kind == "workable":
        for j in data.get("jobs", []):
            loc = ", ".join(x for x in (j.get("city"), j.get("country")) if x)
            out.append((j["title"], loc, j.get("department", ""), j.get("url") or j.get("shortlink")))
    elif kind == "lever":
        for j in data:
            c = j.get("categories", {})
            out.append((j["text"], c.get("location", ""), c.get("team", ""), j["hostedUrl"]))
    return out


def render(items):
    li = "".join(
        f'<li><a href="{html.escape(u)}">{html.escape(t)}</a> <span>{html.escape(l)}</span> <span>{html.escape(d)}</span></li>'
        for t, l, d, u in items
    )
    return f"<html><head><title>Open positions</title></head><body><main><h1>Open positions</h1><ul>{li}</ul></main></body></html>"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--captures", type=Path, required=True)
    p.add_argument("--groups", nargs="*")
    a = p.parse_args()
    raw_dir = a.captures / "adapter_raw"
    raw_dir.mkdir(exist_ok=True)
    with httpx.Client(headers={"User-Agent": UA, "Accept": "application/json"}, timeout=30) as client:
        for site_file in sorted(a.captures.glob("captures/*/site.json")):
            site = json.loads(site_file.read_text())
            if a.groups and site["group"] not in a.groups:
                continue
            seen_boards, changed = set(), 0
            for rec in site["records"]:
                ep = board_endpoint(rec["url"])
                if not ep or rec["state"] == "ok" or ep[1] in seen_boards:
                    continue
                if urlsplit(rec["url"]).path.strip("/").count("/") > 0:
                    continue  # board root only
                kind, api, tenant = ep
                seen_boards.add(api)
                time.sleep(1.0)
                try:
                    r = client.get(api)
                    r.raise_for_status()
                    data = r.json()
                except (httpx.HTTPError, ValueError) as exc:
                    print(site["group"], kind, "adapter failed", type(exc).__name__)
                    continue
                items = rows(kind, data, rec["url"], tenant)
                page = render(items).encode()
                digest = hashlib.sha256(page).hexdigest()
                name = f"adapter-{digest[:16]}.html"
                (a.captures / "captures" / site["group"] / "html" / name).write_bytes(page)
                (raw_dir / f"{site['group']}-{kind}-{tenant}.json").write_bytes(r.content)
                posting_hosts = {urlsplit(u).hostname for _, _, _, u in items if u}
                site["hosts"] = sorted(set(site["hosts"]) | posting_hosts)
                for h in posting_hosts:
                    if GH.match(h) or h in ("jobs.ashbyhq.com", "apply.workable.com", "jobs.lever.co"):
                        site["prefixes"].setdefault(h, [])
                        if f"/{tenant}" not in site["prefixes"][h]:
                            site["prefixes"][h].append(f"/{tenant}")
                rec.update(state="ok", final=rec["url"], file=f"captures/{site['group']}/html/{name}", sha256=digest,
                           requests=1, bytes=len(r.content), note=f"adapter:{kind}", title="Open positions")
                changed += 1
                print(site["group"], kind, tenant, "rows", len(items), "bytes", len(r.content))
            if changed:
                site_file.write_text(json.dumps(site, indent=1))


if __name__ == "__main__":
    main()
