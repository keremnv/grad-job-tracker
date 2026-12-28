"""Loopback-only acquisition contract probe. No API keys, DB or live sites.

Run in repo: python docs/archive/b2/probe.py (install httpx, repo package).
Alternatively load a verified feeds.py via --reference PATH.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.util
import json
import platform
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urljoin
from urllib.request import Request, HTTPRedirectHandler, build_opener, ProxyHandler
from urllib.error import HTTPError

import httpx

PAYLOAD = b'{\n  "jobs": [{"title":"Graduate Engineer","id":1,"internal_job_id":2,"absolute_url":"https://boards.greenhouse.io/example/jobs/1","location":{"name":"Manchester"},"content":"<p>Apply now.</p>"}], "meta":{"total":1}\n}\n'
HTML = "<html><h1>Graduate programme</h1><p>Applications open in September.</p></html>".encode()

@contextmanager
def server():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass
        def do_GET(self):
            with self.server.lock:
                self.server.hits.append(self.path)
                count = self.server.hits.count(self.path)
            status, headers, body = 200, {}, HTML
            if self.path == "/board":
                headers = {"Content-Type": "application/json", "ETag": '"v1"'}
                if self.headers.get("If-None-Match") == '"v1"':
                    status, body = 304, b""
                else:
                    body = PAYLOAD
            elif self.path == "/incomplete-board":
                headers = {"Content-Type": "application/json"}
                body = PAYLOAD.replace(b'"total":1', b'"total":2')
            elif self.path == "/redirect-html":
                status, headers, body = 302, {"Location": "/programme"}, b""
            elif self.path == "/programme":
                headers = {"Content-Type": "text/html; charset=utf-8"}
            elif self.path == "/oversize-html":
                headers = {"Content-Type": "text/html; charset=utf-8"}
                body = b"x" * (5 * 1024 * 1024 + 17)
            elif self.path == "/redirect":
                status, headers, body = 302, {"Location": "/board"}, b""
            elif self.path == "/robots.txt":
                body = b"User-agent: *\nDisallow: /blocked\n"
            elif self.path == "/temporary":
                if count == 1:
                    status, headers, body = 503, {"Retry-After": "0"}, b"Unavailable"
            elif self.path == "/challenge":
                status, headers, body = 403, {"Cf-Mitigated": "challenge"}, b"Forbidden"
            elif self.path == "/too-big":
                body = b"x" * 20000
            elif self.path == "/truncated":
                headers = {"Content-Length": "999"}
                body = b"partial"
            elif self.path == "/delayed":
                threading.Event().wait(0.08)
            self.send_response(status)
            if "Content-Length" not in headers:
                self.send_header("Content-Length", str(len(body)))
            for k,v in headers.items():
                self.send_header(k,v)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.hits, server.lock = [], threading.Lock()
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield server, f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        worker.join()

class BudgetExhausted(Exception):
    pass

class BodyTooLarge(Exception):
    pass

class ProbeClient:
    """A test-only, single-process, explicit GET transport with a shared attempt cap."""
    def __init__(self, base, cap):
        self.base, self.cap, self.ledger = base, cap, []
        self.lock = threading.Lock()
        self.client = httpx.Client(
            follow_redirects=False, trust_env=False,
            transport=httpx.HTTPTransport(retries=0, trust_env=False),
            headers={"Accept-Encoding": "identity"}, timeout=2.0,
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.close()

    def fetch(self, path, headers=None, limit=8192):
        # Exact loopback-only fixture scope. Every dispatch reserves capacity first.
        assert path.startswith("/") and not path.startswith("//")
        url = self.base + path
        with self.lock:
            if len(self.ledger) >= self.cap:
                raise BudgetExhausted
            event = {"path": path, "status": None, "complete": False}
            self.ledger.append(event)
        try:
            with self.client.stream("GET", url, headers=headers) as r:
                event["status"] = r.status_code
                event["headers"] = list(r.headers.multi_items())
                # Preserve content-coded representation payload, not TLS/chunk framing.
                payload = bytearray()
                for chunk in r.iter_raw(chunk_size=4096):
                    if len(payload) + len(chunk) > limit:
                        raise BodyTooLarge
                    payload.extend(chunk)
                content = bytes(payload)
                event.update(complete=True, sha256=hashlib.sha256(content).hexdigest(),
                             length=len(content))
                return r.status_code, content, r.headers
        except (httpx.HTTPError, BodyTooLarge) as exc:
            event["failure"] = type(exc).__name__
            raise

def check_raises(exc, f, *args, **kwargs):
    try:
        f(*args, **kwargs)
    except exc:
        return
    raise AssertionError(f"{exc} not raised")

def reference(path):
    if path is None:
        from jobwatch import feeds
        return feeds
    spec = importlib.util.spec_from_file_location("reference_feeds", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module

def check_jev_fetcher():
    from jevcrawl import __version__
    from jevcrawl.fetch.http import Fetcher, MAX_BODY_BYTES
    async def probe(base):
        # Match upstream's redirect setting with an injected client; HTTP/1.1
        # is sufficient for this fixture. No Jev decision client is loaded.
        async with httpx.AsyncClient(follow_redirects=True, max_redirects=5,
                                     trust_env=False) as client:
            fetcher = Fetcher(client)
            redirected = await fetcher.fetch(base + "/redirect-html")
            capped = await fetcher.fetch(base + "/oversize-html")
            assert redirected.ok and redirected.final_url == base + "/programme"
            assert capped.ok and len(capped.html) == MAX_BODY_BYTES
        async with httpx.AsyncClient(follow_redirects=False, trust_env=False) as client:
            stopped = await Fetcher(client).fetch(base + "/redirect-html")
            assert not stopped.ok and stopped.status == 302
        return {
            "version": __version__, "redirect_followed": redirected.ok,
            "oversize_bytes_served": MAX_BODY_BYTES + 17,
            "oversize_bytes_returned": len(capped.html),
            "oversize_marked_ok": capped.ok, "no_follow_status": stopped.status,
        }
    with server() as (s, base):
        result = asyncio.run(probe(base))
        assert s.hits == ["/redirect-html", "/programme", "/oversize-html", "/redirect-html"]
        result["server_paths"] = s.hits
        return result

def run(ref, with_jev=False):
    results = {}
    with server() as (s, base):
        check_raises(ValueError, ref.request_json, base + "/redirect")
        assert s.hits == ["/redirect", "/board"]
        results["current_urllib_rejects_after_following"] = list(s.hits)
        s.hits.clear()
        assert ref.request_json(base + "/board") == json.loads(PAYLOAD)
        results["current_urllib_parsed_json"] = True
        check_raises(ValueError, ref.request_text, base + "/truncated")
        check_raises(ValueError, ref.request_text, base + "/too-big", max_bytes=8192)
        try:
            ref.request_text(base + "/challenge")
        except ref.HTTPStatusError as exc:
            assert exc.status == 403 and exc.challenge
        else:
            raise AssertionError("challenge accepted")
        results["current_urllib_truncation_size_challenge_rejected"] = True

        # Standard-library alternative also prevents the unwanted redirect.
        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        opener = build_opener(ProxyHandler({}), NoRedirect())
        s.hits.clear()
        check_raises(HTTPError, opener.open, Request(base + "/redirect"), timeout=2)
        assert s.hits == ["/redirect"]
        results["urllib_with_explicit_no_redirect"] = list(s.hits)

    with server() as (s, base), ProbeClient(base, 2) as p:
        source = {"provider": "greenhouse", "board": "example", "company": "Example"}
        expected = "https://boards-api.greenhouse.io/v1/boards/example/jobs?content=true"
        def old_get_json(url):
            assert url == expected
            return ref.request_json(base + "/board")
        def new_get_json(url, path="/board"):
            assert url == expected
            status, body, _ = p.fetch(path)
            assert status == 200
            return json.loads(body)
        old_stats, new_stats = {}, {}
        old = ref.collect_board(source, get_json=old_get_json, stats=old_stats)
        new = ref.collect_board(source, get_json=new_get_json, stats=new_stats)
        assert old == new and old_stats == new_stats and len(new) == 1
        check_raises(ValueError, ref.collect_board, source,
                     get_json=lambda url: new_get_json(url, "/incomplete-board"))
        results["existing_adapter_parity"] = {
            "records": len(new), "equal": old == new,
            "stats": new_stats, "inconsistent_total_rejected": True
        }

    with server() as (s, base), ProbeClient(base, 10) as p:
        from urllib.robotparser import RobotFileParser
        status, robots, _ = p.fetch("/robots.txt")
        assert status == 200
        rp = RobotFileParser()
        rp.parse(robots.decode().splitlines())
        assert not rp.can_fetch("GraduateJobWatch", base + "/blocked")
        status, body, h = p.fetch("/redirect")
        assert status == 302 and s.hits == ["/robots.txt", "/redirect"]
        assert urljoin(base + "/redirect", h["location"]) == base + "/board"
        status, body, h = p.fetch(h["location"])
        assert status == 200 and body == PAYLOAD
        assert json.loads(body) == json.loads(PAYLOAD)
        digest = hashlib.sha256(body).hexdigest()
        results["payload_bytes_sha256"] = digest
        assert p.ledger[-1]["sha256"] == digest
        assert p.fetch("/board", headers={"If-None-Match": h["etag"]})[:2] == (304,b"")
        # A 304 receipt must reference an earlier representation, not create empty HTML.
        results["conditional_status"] = p.ledger[-1]["status"]
        assert p.fetch("/temporary")[0] == 503
        assert p.fetch("/temporary")[0] == 200
        assert p.fetch("/challenge")[0] == 403
        check_raises(BodyTooLarge, p.fetch, "/too-big")
        check_raises(httpx.RemoteProtocolError, p.fetch, "/truncated")
        assert not p.ledger[-1]["complete"] and not p.ledger[-2]["complete"]
        assert p.fetch("/programme")[0] == 200
        check_raises(BudgetExhausted, p.fetch, "/delayed")
        assert [row["path"] for row in p.ledger] == s.hits
        assert len(s.hits) == 10
        results["sequential_budget"] = {
            "cap": p.cap, "reserved": len(p.ledger), "server_requests": len(s.hits),
            "statuses": [e["status"] for e in p.ledger],
            "failures": [e["failure"] for e in p.ledger if "failure" in e],
        }

    with server() as (s, base), ProbeClient(base, 5) as p:
        p.fetch("/robots.txt")
        def candidate(_):
            try:
                p.fetch("/delayed")
                return True
            except BudgetExhausted:
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            admitted = sum(pool.map(candidate, range(20)))
        assert admitted == 4 and len(s.hits) == len(p.ledger) == 5
        results["concurrent_budget"] = {
            "cap": p.cap, "robots": 1, "candidates": 20,
            "admitted": admitted, "declined": 20-admitted,
            "reserved": len(p.ledger), "server_requests": len(s.hits),
        }

    if with_jev:
        results["jev_fetcher"] = check_jev_fetcher()
    return {"python": platform.python_version(), "httpx": httpx.__version__, "results": results}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference")
    parser.add_argument("--with-jev", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(reference(args.reference), args.with_jev), indent=2))
