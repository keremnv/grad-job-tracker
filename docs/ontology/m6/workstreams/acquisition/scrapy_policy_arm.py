"""Third engine arm: Scrapy owns queue, duplicates, robots.txt, redirects, scope and pacing; project policy sits in its extension points.

M6f compared stock Scrapy with an arm that delegates every fetch to `Crawler.page`. Neither shows whether Scrapy could *replace* our code.
This arm does the most replacement that keeps the rules: Crawler is not used, only the page parser, address rules and keyword scorer.
Experiment only. Downloads come from saved pages; no socket handler is installed.
"""
from collections import Counter
from urllib.parse import urlsplit

import scrapy
from scrapy.downloadermiddlewares.offsite import OffsiteMiddleware
from scrapy.downloadermiddlewares.redirect import RedirectMiddleware
from scrapy.downloadermiddlewares.robotstxt import RobotsTxtMiddleware
from scrapy.exceptions import IgnoreRequest
from scrapy.http import HtmlResponse, Response as RawResponse, TextResponse
from scrapy.robotstxt import RobotParser

from jobwatch.discovery.focused import MAX_CRAWL_DELAY, JevScorer, KeywordScorer, ats, html_page, page_key
from jobwatch.discovery.focused_http import ROBOTS_AGENT, USER_AGENT
from jobwatch.discovery.robots import Robots
from jobwatch.postgres.acquisition_http import Response

REDIRECTS = (301, 302, 303, 307, 308)


class ProjectRobots(RobotParser):
    """The project's rules behind Scrapy's parser interface. `None` text means the file could not be trusted: refuse."""
    def __init__(self, body, spider=None):
        self.rules = None
        try:
            text = body.decode('utf-8-sig')
            if '<html' not in text.lower() and '<!doctype' not in text.lower():
                rules = Robots(text, ROBOTS_AGENT)
                if not rules.request_rate and (rules.crawl_delay or 0) <= MAX_CRAWL_DELAY:
                    self.rules = rules
        except UnicodeError:
            pass

    @classmethod
    def from_crawler(cls, crawler, robotstxt_body):
        return cls(robotstxt_body)

    def allowed(self, url, user_agent):
        u = urlsplit(url)
        return self.rules is not None and self.rules.allowed(u.path + ('?' + u.query if u.query else ''))

    def crawl_delay(self, user_agent):
        return self.rules.crawl_delay if self.rules else None


class RefusingRobots(RobotsTxtMiddleware):
    """Scrapy treats an unreadable robots.txt as permission. Here only 200 with rules, 404 or 410 permit."""
    async def _parse_robots(self, response, netloc, request):
        body = response.body if response.status == 200 else b'' if response.status in (404, 410) else b'<html>'
        await super()._parse_robots(TextResponse(response.url, status=200, body=body, encoding='utf-8'), netloc, request)
        delay = self._parsers[netloc].crawl_delay(ROBOTS_AGENT)
        if delay:
            self.crawler.spider.delays[netloc] = max(delay, 1.0)

    def _robots_error(self, exc, netloc, request):
        waiting, self._parsers[netloc] = self._parsers[netloc], ProjectRobots(b'<html>')
        waiting.callback(self._parsers[netloc])


class ExactHosts(OffsiteMiddleware):
    """Scrapy also admits subdomains, and lets `dont_filter` through."""
    def should_follow(self, request, spider):
        return spider.plan.in_scope(request.url)


class BoundedRedirects(RedirectMiddleware):
    """At most two redirects for a page; robots.txt may only move to the robots.txt of another approved host."""
    def process_response(self, request, response, spider=None):
        result = super().process_response(request, response)
        if isinstance(result, scrapy.Request):
            if result.meta['redirect_times'] > 2 or not self.crawler.spider.plan.in_scope(result.url):
                raise IgnoreRequest('redirect outside the plan')
            if request.meta.get('is_robotstxt_request') and urlsplit(result.url).path != '/robots.txt':
                raise IgnoreRequest('robots.txt moved to another page')
        return result


class SavedPages:
    """Download handler over saved responses. Budget and receipt sit here, the one place every request passes, robots.txt included."""
    lazy = True

    def __init__(self, crawler):
        self.crawler = crawler

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler)

    async def download_request(self, request):
        spider, url = self.crawler.spider, request.url
        host = urlsplit(url).hostname
        if host in spider.blocked or len(spider.fetches) >= spider.plan.request_limit or spider.bytes >= spider.plan.byte_limit:
            raise IgnoreRequest('refused host or budget')
        page = 'is_robotstxt_request' not in request.meta
        if page and 'redirect_times' not in request.meta:
            entry = spider.pending.pop(url, None)
            spider.receipts.append(('select', url, len(spider.pending)))
            if page_key(url) in spider.read and entry is not None:
                raise IgnoreRequest('another version of a page already read')
        spider.receipts.append(('reserve', url, 'page' if page else 'robots'))
        spider.fetches.append(url)
        r = spider.saved.fetch(url, byte_limit=min(spider.plan.page_limit, spider.plan.byte_limit - spider.bytes), deadline=None)
        spider.bytes += r.nbytes
        spider.receipts.append(('record', url, r.status))
        if r.status in (401, 403, 429, 503):
            spider.blocked.add(host)
        if not r.complete:
            raise IgnoreRequest('incomplete response')
        headers = {k: v for k, v in r.metadata['headers']}
        if r.metadata.get('redirect') and r.status in REDIRECTS:
            headers['location'] = r.metadata['redirect']
        kind = HtmlResponse if 'html' in headers.get('content-type', '') else RawResponse
        response = kind(url, status=r.status, headers=headers, body=r.body or b'', request=request)
        request.meta['saved'] = r
        return response

    async def close(self):
        pass


class PolicySpider(scrapy.Spider):
    name = 'policy'
    custom_settings = {
        'DOWNLOAD_HANDLERS_BASE': {}, 'DOWNLOAD_HANDLERS': {'https': SavedPages}, 'ROBOTSTXT_OBEY': True, 'ROBOTSTXT_PARSER': ProjectRobots,
        'DOWNLOADER_MIDDLEWARES_BASE': {ExactHosts: 50, RefusingRobots: 100, BoundedRedirects: 600}, 'USER_AGENT': USER_AGENT,
        'SCHEDULER_PRIORITY_QUEUE': 'scrapy.pqueues.ScrapyPriorityQueue',  # the default spreads requests over hosts before it looks at priority
        'SCHEDULER_MEMORY_QUEUE': 'scrapy.squeues.FifoMemoryQueue', 'CONCURRENT_REQUESTS': 1, 'CONCURRENT_REQUESTS_PER_DOMAIN': 1, 'DOWNLOAD_DELAY': 0,
        'SCRAPER_SLOT_MAX_ACTIVE_SIZE': 1,  # otherwise the next page is chosen before the links of the last one are ranked
        'REFERER_ENABLED': False, 'RETRY_ENABLED': False, 'COOKIES_ENABLED': False, 'HTTPPROXY_ENABLED': False, 'TELNETCONSOLE_ENABLED': False,
        'LOG_ENABLED': False, 'LOGSTATS_INTERVAL': 0, 'FEEDS': {}, 'HTTPERROR_ALLOW_ALL': True, 'REDIRECT_PRIORITY_ADJUST': 10**9}

    def __init__(self, plan, saved, **kwargs):
        super().__init__(**kwargs)
        self.plan, self.saved, self.scorer = plan, saved, KeywordScorer()
        self.start_urls, self.allowed_domains = [plan.seed], list(plan.hosts)
        self.fetches, self.bytes, self.receipts, self.blocked, self.delays = [], 0, [], set(), {}
        self.pending, self.read, self.seen, self.candidates, self.sequence, self.calls = {}, set(), {plan.seed}, set(), 0, 0

    async def start(self):
        yield scrapy.Request(self.plan.seed, callback=self.parse, errback=self.lost, dont_filter=False)

    def lost(self, failure):
        self.receipts.append(('lost', failure.type.__name__))

    def parse(self, response):
        r = response.request.meta['saved']
        page = html_page(response.url, r, self.plan.link_limit)
        first = response.request.meta.get('redirect_urls', [response.url])[0]
        self.seen.add(response.url)
        if page is None:
            return
        self.read |= {page_key(first), page_key(response.url)}
        depth, found = response.meta.get('steps', 0), []
        for link in page.links:
            if address := ats(link.url):
                self.candidates.add(address.key)
            elif link.tag == 'a' and depth < self.plan.depth_limit and self.plan.in_scope(link.url) and link.url not in self.seen:
                self.seen.add(link.url)
                found.append(link)
        for i in range(0, len(found), 24):
            batch = found[i:i + 24]
            if self.calls >= self.plan.model_calls:
                self.pending.clear()
                raise scrapy.exceptions.CloseSpider('model_budget_exhausted')
            self.calls += 1
            scores = self.scorer.score(page, batch, depth)[1]['scores']
            for n, link in enumerate(batch):
                target, hub = scores[f'L{n}_target'], scores[f'L{n}_hub']
                if max(target, hub) >= self.plan.min_score:
                    self.sequence += 1
                    self.pending[link.url] = self.sequence
                    yield scrapy.Request(link.url, callback=self.parse, errback=self.lost, meta={'steps': depth + 1},
                                         priority=round(JevScorer.priority(target, hub, depth) * 10**6))


def run(sites, transport):
    """[(id, plan, pages)] -> one report per site, crawled one after the other in one process."""
    from scrapy.crawler import CrawlerRunner
    from scrapy.utils.defer import deferred_from_coro, maybe_deferred_to_future
    from scrapy.utils.reactor import install_reactor
    install_reactor('twisted.internet.asyncioreactor.AsyncioSelectorReactor')
    from twisted.internet import reactor
    runner, reports = CrawlerRunner(), []

    async def everything():
        for ident, plan, pages in sites:
            crawler = runner.create_crawler(PolicySpider)
            await maybe_deferred_to_future(runner.crawl(crawler, plan=plan, saved=transport(pages)))
            s, stats = crawler.spider, crawler.stats.get_stats()
            reports.append({'id': ident, 'fetches': s.fetches, 'candidates': sorted(s.candidates), 'reason': stats.get('finish_reason'),
                            'receipts': dict(Counter(x[0] for x in s.receipts)), 'delays': sorted(s.delays.values()),
                            'errors': sum(v for k, v in stats.items() if k.startswith('spider_exceptions/') and 'CloseSpider' not in k)})
    failed = []

    def start():
        d = deferred_from_coro(everything())
        d.addErrback(failed.append)
        d.addBoth(lambda _: reactor.stop())
    reactor.callWhenRunning(start)
    reactor.run(installSignalHandlers=False)
    if failed:
        failed[0].raiseException()
    return reports
