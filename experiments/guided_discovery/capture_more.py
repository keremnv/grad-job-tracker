"""Pilot B incremental capture: fetch named URLs for already-captured employers into a PRIVATE folder.

Never commit the output. Same rules as capture.py (robots.txt, HTTPS and GET only, manual redirects,
employer and approved-tenant scope, identifying user agent), at one request per --delay seconds per
host. Which URLs to fetch comes from outside: replay misses (pages an arm selected that the graph
lacks, see misses.py) or a reviewed list. Nothing here ranks links, so the capture adds no policy of
its own. A per-employer ledger caps every request, earlier captures included.

Links that capture.py never queues (actions such as login or save-job, and asset files) are
recorded as failed with no request sent, as robots-blocked pages already were. Replay still
charges them one request, the price a crawler would pay for fetching them.
A reviewed scope file may add employer-owned careers hosts linked from the employer's site:
{"group": {"hosts": ["careers.example.com"]}}.
"""

import argparse
import hashlib
import json
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from jevcrawl.segment.blocks import segment_html
from jevcrawl.segment.links import canonical_url

import capture
from capture import ACTION, ASSET, UA, Scope, fetch, tenant


class Extended(Scope):
    """Pilot A scope, its observed tenants, plus reviewed employer-owned careers hosts."""

    def __init__(self, site, extra_hosts=()):
        super().__init__(site["root"])
        for r in site["records"]:
            for u in (r["url"], r["final"]):
                t = tenant(u)
                if t:
                    self.tenants.add(t)
        for a in site.get("approvals", []):
            self.tenants.add((a["tenant"][0], a["tenant"][1]))
        for host, prefixes in site.get("prefixes", {}).items():
            self.tenants.update((host, p) for p in prefixes)
        self.extra = {h.lower() for h in extra_hosts}

    def allows(self, url):
        u = urlsplit(url)
        return super().allows(url) or (
            u.scheme == "https" and u.username is None and (u.hostname or "").lower() in self.extra
        )


def ledger_used(site):
    """Requests already spent on this employer. The first capture: its page requests plus one
    robots.txt per host. Each later batch: the exact number its transport sent (pages, redirects
    and that batch's own robots.txt fetches). An earlier version counted robots.txt once per host
    over all batches, which undercounted by one request per host per later batch."""
    first = [r for r in site["records"] if not r.get("batch")]
    hosts = {urlsplit(r["url"]).hostname for r in first if "robots" not in r.get("note", "")}
    base = sum(r["requests"] for r in first if not r.get("no_request")) + len(hosts)
    return base + sum(b["sent"] for b in site.get("batches", []))


def record(client, scope, url, folder, group, batch):
    rec = dict(url=url, final=url, state="failed", requests=1, bytes=0, targets=[], depth=None,
               batch=batch, fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    path = urlsplit(url).path
    if ASSET.search(path) or ACTION.search(url) or urlsplit(url).scheme != "https":
        return dict(rec, note="excluded:action_or_asset", no_request=True), 0
    before = client.sent[0]
    res = fetch(client, scope, url)
    sent = client.sent[0] - before  # counted by the transport hook, robots.txt fetches included
    rec.update(final=res["final"], state=res["state"], requests=res["requests"], bytes=res["bytes"], note=res["note"])
    if not sent:
        rec["no_request"] = True
    if scope.allows(res["final"]) and res["final"] != url:
        rec["final"] = canonical_url(res["final"])
    elif not scope.allows(res["final"]):
        rec["final"] = url
    body = res.get("body")
    if body is None:
        return rec, sent
    digest = hashlib.sha256(body).hexdigest()
    name = f"{digest[:16]}.html"
    (folder / name).write_bytes(body)
    rec.update(file=f"captures/{group}/html/{name}", sha256=digest)
    try:
        page = segment_html(body.decode("utf8", "replace"), url, final_url=rec["final"])
    except Exception as exc:  # parser failure is recorded, not hidden
        rec.update(state="unresolved", note=f"parse_error:{type(exc).__name__}")
        return rec, sent
    if page.needs_js and rec["state"] == "ok":
        rec.update(state="unresolved", note="js_shell")
    rec["title"] = page.title
    return rec, sent


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--captures", type=Path, required=True, help="private folder holding captures/<group>/site.json")
    p.add_argument("--want", type=Path, required=True, help='{"group": ["url", ...]}')
    p.add_argument("--scope", type=Path, help="reviewed extra careers hosts per group")
    p.add_argument("--max-total", type=int, default=400, help="requests per employer, all captures included")
    p.add_argument("--delay", type=float, default=2.0)
    p.add_argument("--batch", required=True)
    a = p.parse_args()
    capture.DELAY = a.delay
    want = json.loads(a.want.read_text())
    extra = json.loads(a.scope.read_text()) if a.scope else {}
    report = {}
    from concurrent.futures import ThreadPoolExecutor

    def one(group):
        site_file = a.captures / "captures" / group / "site.json"
        site = json.loads(site_file.read_text())
        scope = Extended(site, extra.get(group, {}).get("hosts", []))
        have = {canonical_url(r["url"]) for r in site["records"]}
        todo = [u for u in dict.fromkeys(canonical_url(u) for u in want[group]) if u not in have]
        folder = a.captures / "captures" / group / "html"
        folder.mkdir(parents=True, exist_ok=True)
        used, notes, skipped = ledger_used(site), Counter(), 0
        sent_box = [0]

        def count(request):
            sent_box[0] += 1

        with httpx.Client(headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml"},
                          event_hooks={"request": [count]}) as client:
            client.sent = sent_box
            for url in todo:
                if used + 7 > a.max_total:  # a fetch can take a robots.txt request and five redirects
                    skipped += 1
                    continue
                rec, sent = record(client, scope, url, folder, group, a.batch)
                used += sent
                site["records"].append(rec)
                notes[rec["state"] + (":" + rec["note"] if rec.get("note") else "")] += 1
        hosts = {urlsplit(r["url"]).hostname for r in site["records"]} | {urlsplit(r["final"]).hostname for r in site["records"]}
        site["hosts"] = sorted(set(site["hosts"]) | hosts | scope.extra)
        prefixes = site.get("prefixes", {})
        for host, ps in scope.prefixes().items():
            prefixes[host] = sorted(set(prefixes.get(host, [])) | set(ps))
        site["prefixes"] = prefixes
        site.setdefault("batches", []).append(dict(batch=a.batch, wanted=len(todo), skipped_for_cap=skipped,
                                                   sent=sent_box[0], ledger_after=used))
        site_file.write_text(json.dumps(site, indent=1))
        return group, dict(wanted=len(todo), skipped_for_cap=skipped, sent=sent_box[0], ledger=used, states=dict(notes))

    with ThreadPoolExecutor(8) as ex:
        for group, row in ex.map(one, [g for g in want if want[g]]):
            report[group] = row
            print(group, row, flush=True)
    log = a.captures / "capture_more_log.jsonl"
    with log.open("a") as out:
        print(json.dumps(dict(batch=a.batch, at=time.time(), report=report, robots=len(capture.ROBOTS_LEDGER))), file=out)


if __name__ == "__main__":
    main()
