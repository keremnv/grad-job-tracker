"""Offline Scrapy 2.20 / Protego 0.7 comparison; no socket downloader.

This is a spike, not a second production crawler. M6e remains authoritative.
The standard arm uses Scrapy's scheduler/robots middleware and our source-aware
parser + keyword scorer; the guarded arm uses Scrapy's scheduler but delegates
fetches to M6e's page boundary (robots, redirects, budget, receipts).
Both have only a fixture download handler and compare site traversal, not board
verification, DB publication, or live recall.
"""
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import random
import sys

from jobwatch.discovery.focused import Crawler, JevScorer, KeywordScorer, Plan, ats, html_page
from jobwatch.discovery.focused_http import ROBOTS_AGENT, USER_AGENT
from jobwatch.discovery.robots import Robots
from jobwatch.postgres.acquisition_http import Response

# Reuse the existing synthetic transport, recorder and fake clock. This
# experiment is intentionally runnable only from a development checkout.
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from test_focused_discovery import FakeClock, Recorder, Transport, response

ROOT = "https://example.org/"
ROBOTS = ROOT + "robots.txt"
CAREERS = ROOT + "careers"
GRAD = ROOT + "graduate"
BOARD_A = "https://jobs.ashbyhq.com/fixture"
BOARD_B = "https://job-boards.greenhouse.io/fixture"


@dataclass
class Fixture:
    name: str
    pages: dict[str, Response]
    limit: int = 24
    seed: str = ROOT
    hosts: tuple[str, ...] = ("example.org",)

    def plan(self):
        return Plan(1, self.seed, self.hosts, request_limit=self.limit)


def fixtures():
    allow = response("User-agent: *\nDisallow:", "text/plain")
    return [
        Fixture("priority", {ROBOTS: allow,
            ROOT: response('<a href="/careers">Careers</a><a href="/graduate">Graduate</a><a href="/about">About</a>'),
            GRAD: response(f'<a href="{BOARD_A}">Apply</a>'),
            CAREERS: response(f'<a href="{BOARD_B}">Jobs</a>')}),
        Fixture("embedded", {ROBOTS: allow,
            ROOT: response(f'<script>let board="{BOARD_A}";</script><iframe src="{BOARD_B}"></iframe>')}),
        Fixture("robots_versioned", {ROBOTS: response(
            "User-agent: PersonalGradJobWatch/0.2\nDisallow: /careers", "text/plain"),
            ROOT: response('<a href="/careers">Careers</a>'),
            CAREERS: response(f'<a href="{BOARD_A}">Apply</a>')}),
        Fixture("robots_refusal", {ROBOTS: response("Refused", "text/plain", status=403),
            ROOT: response(f'<a href="{BOARD_A}">Apply</a>')}),
        Fixture("budget", {ROBOTS: allow, ROOT: response('<a href="/careers">Careers</a>'),
            CAREERS: response(f'<a href="{BOARD_A}">Apply</a>')}, limit=2),
        Fixture("redirect", {ROBOTS: allow, ROOT: response("", status=302, redirect=CAREERS),
            CAREERS: response(f'<a href="{BOARD_A}">Apply</a>')}),
        Fixture("external_redirect", {ROBOTS: allow,
            ROOT: response("", status=302, redirect="https://unapproved.example.net/careers")}),
        Fixture("ties_duplicate", {ROBOTS: allow, ROOT: response(
            '<a href="/careers">Careers</a><a href="/jobs">Jobs</a><a href="/careers">Careers again</a>'),
            CAREERS: response(f'<a href="{BOARD_A}">Apply</a>'),
            ROOT + "jobs": response(f'<a href="{BOARD_B}">Apply</a>')}),
    ]


def baseline(fixture):
    clock, store, transport = FakeClock(), Recorder(), Transport(fixture.pages)
    result = Crawler(fixture.plan(), store, transport, KeywordScorer(),
                     clock=clock, sleep=clock.sleep).run()
    return {"fetches": transport.calls, "candidates": sorted({k for _, k in store.candidates}),
            "reason": result["reason"], "attempt_receipts": len([e for e in store.events if e[0] == "reserve"])}


def robots_comparison():
    from protego import Protego
    cases = [
        ("versioned_agent", "User-agent: PersonalGradJobWatch/0.2\nDisallow: /careers", "/careers"),
        ("partial_agent", "User-agent: Personal\nDisallow: /", "/careers"),
        ("blank_line", "User-agent: *\n\nDisallow: /careers", "/careers"),
        ("repeated_delay", "User-agent: *\nCrawl-delay: 7.5\nCrawl-delay: 2", "/careers"),
        ("malformed_rate", "User-agent: *\nRequest-rate: nonsense", "/careers"),
        ("escaped_unicode", "User-agent: *\nDisallow: /caf%c3%a9", "/café/x"),
    ]
    # Compare library semantics, not assumptions about its API.
    def own(text, path):
        p = Robots(text, ROBOTS_AGENT)
        return [p.allowed(path), p.crawl_delay, p.request_rate]

    def library(text, path):
        p = Protego.parse(text)
        return [p.can_fetch(ROOT.rstrip("/") + path, ROBOTS_AGENT),
                p.crawl_delay(ROBOTS_AGENT), p.request_rate(ROBOTS_AGENT) is not None]

    named = [{"case": n, "existing": own(t, p), "protego": library(t, p)} for n, t, p in cases]
    rng, differences = random.Random(6), 0
    for _ in range(4000):
        rules = [(rng.random() < .5, "/" + "".join(rng.choice("ab/*") for _ in range(rng.randrange(6)))
                  + rng.choice(["", "", "$"])) for _ in range(rng.randrange(1, 5))]
        path = "/" + "".join(rng.choice("ab/") for _ in range(rng.randrange(7)))
        text = "User-agent: *\n" + "\n".join(("Allow: " if a else "Disallow: ") + p for a, p in rules)
        differences += own(text, path) != library(text, path)
    return {"named": named, "generated_cases": 4000, "generated_differences": differences}


def scrapy_comparison(items, arms=(False, True), transport=Transport, observe=None):
    """`arms`, `transport` and `observe` let a replay of saved sites reuse these two arms unchanged; the defaults are the M6f fixtures."""
    import scrapy
    from scrapy.crawler import CrawlerProcess
    from scrapy.exceptions import IgnoreRequest
    from scrapy.http import HtmlResponse
    from scrapy.linkextractors import LinkExtractor

    def html_response(request, url, r):
        headers = dict(r.metadata["headers"])
        if r.metadata.get("redirect"):
            headers["Location"] = r.metadata["redirect"]
        return HtmlResponse(url, status=r.status, headers=headers, body=r.body or b"",
                            encoding="utf-8", request=request)

    class FixtureHandler:
        # A real Scrapy download handler, deliberately no HTTP implementation.
        def __init__(self, crawler):
            self.crawler = crawler

        @classmethod
        def from_crawler(cls, crawler):
            return cls(crawler)

        async def download_request(self, request):
            spider = self.crawler.spider
            url = request.url
            if spider.guarded:
                state = spider.authority
                pending = spider.pending.pop(url, None)
                decision = None if pending is None else state.store.select(
                    pending[2], [entry[2] for entry in sorted(spider.pending.values())],
                    state.plan.request_limit-state.requests, max(0, state.plan.byte_limit-state.bytes))
                if not state.room() or (url in spider.visited and pending is not None):
                    raise IgnoreRequest("guarded stop or duplicate")
                actual, r, receipt = state.page(url, decision)
                if r is None:
                    raise IgnoreRequest("guarded refusal")
                request.meta["fixture_receipt"] = receipt[1]
                request.meta["fixture_decision"] = decision
                request.meta["fixture_response"] = r
                spider.visited.update((url, actual))
                return html_response(request, actual, r)
            if not spider.fixture.plan().in_scope(url):
                spider.guard_denials.append([url, "scope"])
                raise IgnoreRequest("not in fixture plan")
            if len(spider.fetches) >= spider.fixture.limit:
                spider.guard_denials.append([url, "budget"])
                raise IgnoreRequest("request budget")
            spider.fetches.append(url)
            if url not in spider.fixture.pages:
                spider.guard_denials.append([url, "missing fixture"])
                raise IgnoreRequest("missing fixture")
            r = spider.fixture.pages[url]
            return html_response(request, url, r)

        async def close(self):
            pass

    class FocusedSpider(scrapy.Spider):
        name = "synthetic_focused"

        def __init__(self, fixture, guarded=False, **kwargs):
            super().__init__(**kwargs)
            self.fixture = fixture
            self.allowed_domains = list(fixture.hosts)
            self.start_urls = [fixture.seed]
            self.fetches, self.guard_denials, self.parse_errors = [], [], []
            self.candidates, self.generic_candidates = set(), set()
            self.seen = {fixture.seed}
            self.scorer = KeywordScorer()
            self.guarded = guarded
            self.pending, self.visited, self.sequence = {}, set(), 0
            if guarded:
                clock = FakeClock()
                self.authority = Crawler(fixture.plan(), Recorder(), transport(fixture.pages),
                                         self.scorer, clock=clock, sleep=clock.sleep)
                self.authority.deadline = clock() + self.authority.plan.time_limit_ms / 1000
                self.authority.store.start(self.authority.plan, self.scorer.model)
                self.fetches = self.authority.transport.calls
                self.seen = self.authority.seen

        def parse(self, result):
            depth = result.meta.get("depth", 0)
            r = Response(result.status, {"headers": [("content-type",
                result.headers.get("content-type", b"").decode("ascii"))], "omitted_names": []},
                result.body, True, None)
            if self.guarded:
                r = result.meta["fixture_response"]
            page = html_page(result.url, r, self.fixture.plan().link_limit)
            if page is None:
                return
            for link in LinkExtractor().extract_links(result):
                if address := ats(link.url):
                    self.generic_candidates.add(address.key)
            children = []
            ids = (self.authority.store.document(result.url, result.meta["fixture_receipt"], r,
                   page, result.meta["fixture_decision"]) if self.guarded else [None]*len(page.links))
            for link, ref in zip(page.links, ids, strict=True):
                if address := ats(link.url):
                    self.candidates.add(address.key)
                    if self.guarded:
                        self.authority.store.candidate(ref, address, result.meta["fixture_decision"])
                elif link.tag == "a" and depth < self.fixture.plan().depth_limit and self.fixture.plan().in_scope(link.url) and link.url not in self.seen:
                    self.seen.add(link.url)
                    children.append((link, ref))
            if not children:
                return
            # Only small fixtures, below M6e's 24-link score-batch limit.
            question, receipt = self.scorer.score(page, [link for link, _ in children], depth)
            refs = (self.authority.store.scores([ref for _, ref in children],
                     question, receipt, depth) if self.guarded else [None]*len(children))
            for i, ((link, _), ref) in enumerate(zip(children, refs, strict=True)):
                target, hub = receipt["scores"][f"L{i}_target"], receipt["scores"][f"L{i}_hub"]
                if max(target, hub) >= self.fixture.plan().min_score:
                    # Fixture priorities are well separated. For deployment,
                    # preserve all score ordering/ties, including Jev floats.
                    priority = JevScorer.priority(target, hub, depth)
                    if self.guarded:
                        self.sequence += 1
                        self.pending[link.url] = (-priority, self.sequence, ref)
                    yield scrapy.Request(link.url, priority=round(priority*10**9),
                                         dont_filter=self.guarded, callback=self.parse, errback=self.err)

        def err(self, failure):
            self.parse_errors.append(failure.type.__name__)

    settings = {
        "DOWNLOAD_HANDLERS_BASE": {},
        "DOWNLOAD_HANDLERS": {"http": FixtureHandler, "https": FixtureHandler},
        "ROBOTSTXT_OBEY": True, "ROBOTSTXT_USER_AGENT": ROBOTS_AGENT, "USER_AGENT": USER_AGENT,
        "CONCURRENT_REQUESTS": 1, "CONCURRENT_REQUESTS_PER_DOMAIN": 1, "DOWNLOAD_DELAY": 0,
        "SCHEDULER_MEMORY_QUEUE": "scrapy.squeues.FifoMemoryQueue",
        "DEPTH_PRIORITY": 0, "RETRY_ENABLED": False, "COOKIES_ENABLED": False,
        "HTTPPROXY_ENABLED": False, "TELNETCONSOLE_ENABLED": False,
        "LOG_ENABLED": False, "LOG_INSTALL_ROOT_HANDLER": False, "LOGSTATS_INTERVAL": 0, "FEEDS": {},
    }
    process = CrawlerProcess(settings)
    crawlers = []
    for fixture in items:
        for guarded in arms:
            crawler = process.create_crawler(FocusedSpider)
            if guarded:
                # Existing Crawler.page handles robots, redirects and reservations
                # at the actual fetch boundary. Do not duplicate these in Scrapy.
                crawler.settings.set("ROBOTSTXT_OBEY", False, priority="spider")
                crawler.settings.set("REDIRECT_ENABLED", False, priority="spider")
            process.crawl(crawler, fixture=fixture, guarded=guarded)
            crawlers.append((fixture, guarded, crawler))
    process.start(install_signal_handlers=False)
    reports = []
    for fixture, guarded, crawler in crawlers:
        spider = crawler.spider
        stats = crawler.stats.get_stats()
        if any(key.startswith("spider_exceptions/") for key in stats):
            raise RuntimeError(f"{fixture.name}: spider exception")
        if observe:
            observe(fixture, guarded, spider, stats)
        reports.append({"case": fixture.name, "arm": "guarded" if guarded else "standard",
                        "attempt_receipts": (len([e for e in spider.authority.store.events if e[0] == "reserve"])
                                             if guarded else None),
                        "fetches": spider.fetches,
                        "candidates": sorted(spider.candidates),
                        "generic_link_extractor_candidates": sorted(spider.generic_candidates),
                        "guard_denials": spider.guard_denials,
                        "parse_errors": dict(Counter(spider.parse_errors)),
                        "finish_reason": stats.get("finish_reason")})
    return reports


def main():
    import scrapy
    from importlib.metadata import version

    items = fixtures()
    existing = {f.name: baseline(f) for f in items}
    compared = scrapy_comparison(items)
    for result in compared:
        old = existing[result["case"]]
        result["baseline"] = old
        result["same_fetch_trace"] = result["fetches"] == old["fetches"]
        result["same_candidates"] = result["candidates"] == old["candidates"]
    summary = {}
    for arm in ("standard", "guarded"):
        rows = [r for r in compared if r["arm"] == arm]
        summary[arm] = {"cases": len(rows), "same_fetch_trace": sum(r["same_fetch_trace"] for r in rows),
                        "same_candidates": sum(r["same_candidates"] for r in rows)}
    report = {"scrapy_version": scrapy.__version__, "protego_version": version("protego"),
              "robots": robots_comparison(), "cases": compared, "summary": summary}
    print(json.dumps(report, indent=2, sort_keys=True))
    if not all(r["same_fetch_trace"] and r["same_candidates"] and
               r["attempt_receipts"] == len(r["fetches"]) for r in compared if r["arm"] == "guarded"):
        raise SystemExit("guarded Scrapy fixture regression")


if __name__ == "__main__":
    main()
