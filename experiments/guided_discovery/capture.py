"""Bounded, polite capture of public employer pages into a PRIVATE folder.

Never commit the output. Policy independent: breadth-first order, fixed caps, no scoring.
Honours robots.txt, one request per second per host, identifies itself, HTTPS only.
Employer scope is the root registrable domain. An external applicant-tracking system (ATS)
tenant is entered only when an in-scope page links to it, and only that tenant is approved
(recorded in approvals.json). Requests are counted per page (1 + redirects). Robots.txt
fetches are a separate ledger.
"""

import argparse
import hashlib
import json
import re
import threading
import time
import urllib.robotparser
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from jevcrawl.segment.blocks import segment_html
from jevcrawl.segment.links import canonical_url

UA = "gjw-d1-pilot-research-crawler/0.1 (bounded crawl-graph experiment; robots.txt honoured)"
MAX_BYTES = 2_000_000
DELAY = 1.0
ASSET = re.compile(
    r"\.(?:pdf|zip|png|jpe?g|gif|webp|svg|ico|css|js|mp4|mp3|woff2?|ttf|xml|json|docx?|xlsx?|pptx?)$",
    re.I,
)
ACTION = re.compile(
    r"(?:save[-_]?job|log[-_]?in|log[-_]?out|sign[-_]?in|sign[-_]?out|register|unsubscribe|delete|remove|add[-_]?to[-_]?(?:cart|basket|favou?rites?|shortlist))",
    re.I,
)
# host regex -> kind. path: tenant is first path segment. host: whole host is the tenant.
ATS = [
    (r"^jobs(?:\.eu)?\.lever\.co$", "path"),
    (r"^(?:job-)?boards(?:\.eu)?\.greenhouse\.io$", "path"),
    (r"^jobs\.ashbyhq\.com$", "path"),
    (r"^apply\.workable\.com$", "path"),
    (r"^(?:jobs|careers)\.smartrecruiters\.com$", "path"),
    (r"^[\w-]+\.myworkdayjobs\.com$", "host"),
    (r"^[\w-]+\.avature\.net$", "host"),
    (r"^[\w-]+\.teamtailor\.com$", "host"),
    (r"^[\w-]+\.recruitee\.com$", "host"),
    (r"^[\w-]+\.pinpointhq\.com$", "host"),
    (r"^[\w-]+\.bamboohr\.com$", "host"),
    (r"^[\w-]+\.breezy\.hr$", "host"),
    (r"^[\w-]+\.jobs\.personio\.(?:de|com)$", "host"),
    (r"^[\w-]+\.(?:successfactors|sapsf)\.(?:com|eu)$", "host"),
    (r"^[\w-]+\.icims\.com$", "host"),
    (r"^[\w-]+\.taleo\.net$", "host"),
    (r"^[\w-]+\.oraclecloud\.com$", "host"),
]


def tenant(url):
    """Return (host, path_prefix_or_None) when url is on a known ATS, else None."""
    u = urlsplit(url)
    host = (u.hostname or "").lower()
    for pattern, kind in ATS:
        if re.match(pattern, host):
            if kind == "host":
                return (host, None)
            seg = u.path.strip("/").split("/")[0].lower()
            return (host, "/" + seg) if seg else None
    return None


def base_domain(host):
    parts = host.lower().split(".")
    if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "ac", "gov"} and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


class Scope:
    def __init__(self, root):
        self.root_host = urlsplit(root).hostname.lower()
        t = tenant(root)
        self.base = None if t else base_domain(self.root_host)
        self.tenants = {t} if t else set()
        self.hosts = {self.root_host}

    def employer(self, url):
        h = (urlsplit(url).hostname or "").lower()
        return self.base is not None and (h == self.base or h.endswith("." + self.base))

    def tenant_ok(self, url):
        t = tenant(url)
        return t is not None and t in self.tenants

    def allows(self, url):
        u = urlsplit(url)
        return u.scheme == "https" and u.username is None and (
            self.employer(url) or self.tenant_ok(url)
        )

    def prefixes(self):
        out = {}
        for host, prefix in self.tenants:
            if prefix:
                out.setdefault(host, []).append(prefix)
        return out


class Throttle:
    def __init__(self):
        self.last, self.lock = {}, threading.Lock()

    def wait(self, host):
        with self.lock:
            now = time.monotonic()
            at = max(self.last.get(host, 0) + DELAY, now)
            self.last[host] = at
        time.sleep(max(0, at - now))


THROTTLE = Throttle()
ROBOTS, ROBOTS_LOCK, ROBOTS_LEDGER = {}, threading.Lock(), []


def robots_ok(client, url):
    u = urlsplit(url)
    key = f"{u.scheme}://{u.netloc}"
    with ROBOTS_LOCK:
        rp = ROBOTS.get(key)
    if rp is None:
        rp = urllib.robotparser.RobotFileParser()
        THROTTLE.wait(u.netloc)
        status = None
        try:
            r = client.get(key + "/robots.txt", timeout=15)
            status = r.status_code
            if status == 200:
                rp.parse(r.text.splitlines())
            elif status in (401, 403) or status >= 500:
                rp.disallow_all = True
            else:
                rp.allow_all = True
        except httpx.HTTPError:
            rp.disallow_all = True
        with ROBOTS_LOCK:
            ROBOTS[key] = rp
            ROBOTS_LEDGER.append(dict(host=u.netloc, status=status))
    return rp.can_fetch(UA, url)


def fetch(client, scope, url):
    """Follow up to 5 redirects manually. Returns dict(state, final, requests, bytes, body, note)."""
    cur, requests = url, 0
    for _ in range(6):
        if not scope.allows(cur):
            return dict(state="failed", final=cur, requests=max(requests, 1), bytes=0, note="out_of_scope")
        if not robots_ok(client, cur):
            return dict(state="failed", final=cur, requests=max(requests, 1), bytes=0, note="robots")
        THROTTLE.wait(urlsplit(cur).netloc)
        requests += 1
        try:
            with client.stream("GET", cur, timeout=20, follow_redirects=False) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    nxt = canonical_url(urljoin(cur, r.headers["location"]))
                    t = tenant(nxt)
                    if t and not scope.allows(nxt) and scope.employer(cur) and len(scope.tenants) < 3:
                        scope.tenants.add(t)
                    cur = nxt
                    continue
                ctype = r.headers.get("content-type", "")
                chunks, size, cut = [], 0, False
                for chunk in r.iter_bytes():
                    chunks.append(chunk)
                    size += len(chunk)
                    if size > MAX_BYTES:
                        cut = True
                        break
                body = b"".join(chunks)[:MAX_BYTES]
                if r.status_code != 200:
                    return dict(state="failed", final=cur, requests=requests, bytes=size, note=f"http_{r.status_code}")
                if "html" not in ctype.lower():
                    return dict(state="failed", final=cur, requests=requests, bytes=size, note="non_html")
                return dict(state="partial" if cut else "ok", final=cur, requests=requests, bytes=size, body=body, note="truncated" if cut else "")
        except httpx.HTTPError as exc:
            return dict(state="failed", final=cur, requests=requests, bytes=0, note=type(exc).__name__)
    return dict(state="failed", final=cur, requests=requests, bytes=0, note="redirect_loop")


def crawl_site(spec, out, max_pages, max_depth, ats_pages=60):
    group, root = spec["group"], canonical_url(spec["root"])
    scope = Scope(root)
    folder = out / "captures" / group / "html"
    folder.mkdir(parents=True, exist_ok=True)
    records, seen, queue, approvals = [], {root}, deque([(root, 0)]), []
    def visit(client, url, depth, q, only_tenant, limit):
        res = fetch(client, scope, url)
        rec = dict(url=url, final=res["final"], state=res["state"], requests=res["requests"],
                   bytes=res["bytes"], targets=[], note=res["note"], depth=depth)
        if scope.allows(res["final"]) and res["final"] != url:
            rec["final"] = canonical_url(res["final"])
        body = res.get("body")
        if body is None:
            return rec
        digest = hashlib.sha256(body).hexdigest()
        name = f"{digest[:16]}.html"
        (folder / name).write_bytes(body)
        rec.update(file=f"captures/{group}/html/{name}", sha256=digest)
        try:
            page = segment_html(body.decode("utf8", "replace"), url, final_url=rec["final"])
        except Exception as exc:  # parser failure is recorded, not hidden
            rec.update(state="unresolved", note=f"parse_error:{type(exc).__name__}")
            return rec
        if page.needs_js and rec["state"] == "ok":
            rec.update(state="unresolved", note="js_shell")
        rec["title"] = page.title
        if depth < limit and rec["state"] in ("ok", "partial", "unresolved"):
            for a in page.links:
                u = canonical_url(a.url)
                if u in seen or ASSET.search(urlsplit(u).path) or ACTION.search(u) or urlsplit(u).scheme != "https":
                    continue
                t = tenant(u)
                if t and not scope.allows(u) and (scope.employer(rec["final"]) or scope.tenant_ok(rec["final"])) and len(scope.tenants) < 3:
                    scope.tenants.add(t)
                    approvals.append(dict(tenant=list(t), linked_from=rec["final"], anchor=a.text[:80]))
                if scope.allows(u) and (not only_tenant or scope.tenant_ok(u)):
                    seen.add(u)
                    q.append((u, depth + 1))
        return rec

    with httpx.Client(headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml"}) as client:
        while queue and len(records) < max_pages:
            url, depth = queue.popleft()
            records.append(visit(client, url, depth, queue, False, max_depth))
        # Phase 2: separately budgeted capture of approved ATS tenants entered from the employer.
        seeds = deque((u, 0) for u, _ in queue if scope.tenant_ok(u))
        ats_records = 0
        while seeds and ats_records < ats_pages:
            url, depth = seeds.popleft()
            records.append(visit(client, url, depth, seeds, True, 3))
            ats_records += 1
    hosts = sorted({urlsplit(r["url"]).hostname for r in records} | {urlsplit(r["final"]).hostname for r in records})
    return dict(group=group, root=root, hosts=hosts, prefixes=scope.prefixes(), records=records,
                approvals=approvals, uncaptured_queue=len(queue), redact=spec.get("redact", []))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--employers", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--max-pages", type=int, default=80)
    p.add_argument("--max-depth", type=int, default=4)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--ats-pages", type=int, default=60)
    a = p.parse_args()
    specs = json.loads(a.employers.read_text())
    a.out.mkdir(parents=True, exist_ok=True)

    def one(spec):
        res = crawl_site(spec, a.out, a.max_pages, a.max_depth, a.ats_pages)
        (a.out / "captures" / spec["group"] / "site.json").write_text(json.dumps(res, indent=1))
        n = res["records"]
        print(spec["group"], len(n), {s: sum(r["state"] == s for r in n) for s in ("ok", "partial", "unresolved", "failed")},
              "tenants", res["prefixes"] or [t["tenant"] for t in res["approvals"]], flush=True)
        return res

    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(one, specs))
    (a.out / "robots_ledger.json").write_text(json.dumps(ROBOTS_LEDGER, indent=1))


if __name__ == "__main__":
    main()
