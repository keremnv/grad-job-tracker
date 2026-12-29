# B2 · Acquisition transport probe

21 December 2026 · Proposed implementation direction, no deployment.

## Recommendation

Keep the existing ATS enumeration adapters and their count, identity, coverage and atomic publication contracts. Provide their injected `get_json` and `get_text` callbacks through a common acquisition transport. Use HTTPX initially; JevCrawl already uses it. Retain JevCrawl's link parsing, target/hub scoring and best-first frontier as applicable, adapting its fetching and stopping rules to persistent recruitment discovery. Do not treat its answer passages or its truncated HTML as the immutable capture. Use a separately budgeted Playwright renderer only when a structured endpoint or static HTML cannot supply the required content.

| Alternative | Assessment |
| --- | --- |
| Existing urllib client | Smallest change. Can prevent automatic redirects with a custom opener. Good reference implementation. |
| HTTPX | Preferred shared transport. Supports sync and async clients, explicit redirects, streaming and connection reuse. |
| Scrapy | Strong mature alternative for a larger crawl workload: priority scheduling, middleware, retries, backpressure and AutoThrottle. Needs integration with our existing ATS adapters, request reservations and evidence records. |
| Crawlee Python | Attractive if browser-heavy acquisition emerges. Its crawler-level request count can overshoot under concurrency; a hard attempt limit still needs a lower-level gate. |
| Playwright | Optional rendering backend. Keep rendered DOM separate from HTTP response evidence. Require bounded routing and network accounting before live use. |

The cross-framework comparison is based on documentation and code inspection. Scrapy and Crawlee were not installed here (package retrieval unavailable); the Playwright Python package is present but its browser executable is missing. No measured comparison of their throughput, reliability or real-site coverage is claimed.

## Loopback experiment

[Probe](probe.py) · [Results](results.json). CPython 3.12.16, HTTPX 0.28.1. Current ATS adapter source at [79b13ae](https://github.com/keremnv/grad-job-tracker/blob/79b13ae8bb57c728ba71d98579c3a07888c26495/src/jobwatch/feeds.py), blob `03bc4b16a5d522a548f75e3e514a55f71ac90e29`. Upstream JevCrawl [fetcher at 7aed9b7](https://github.com/RayenMlayeh/jevcrawl/blob/7aed9b7cdaf110ab74b7e4a2c7387373f13a7f7c/jevcrawl/fetch/http.py), version 0.2.0. Only the upstream fetch module and its version/logging dependencies were loaded, using injected HTTP/1.1 HTTPX clients with the indicated redirect policies. No Jev inference, real employer requests, production DB or AWS operations. Two executions emitted identical JSON.

- Current `request_json` rejects an unexpected redirect after the server has received both the first and destination requests. urllib with an explicit no-redirect opener stops before the destination. HTTPX likewise supports this.
- The current Greenhouse adapter returned identical postings and stats using either its existing client or a loopback HTTPX callback; its incomplete-total validation remained effective.
- The current text helper rejected truncated and oversized bodies and recognised a 403 bot challenge.
- The prototype reserved attempts before dispatch. A sequential cap of 10 counted robots.txt, redirects, a conditional 304, a transient 503 and its explicit retry, a challenge, oversize and incomplete responses. Exactly 10 requests reached the server. Concurrent cap 5 admitted one robots request and four of 20 candidates, with exactly 5 server requests.
- The raw representation payload retained its hash. A 304 receipt should reference the relevant earlier representation; the probe records the 304 response, it does not implement persistent validator linkage.
- JevCrawl's fetcher, with redirect following enabled, fetched both redirect and destination. A 5 MiB + 17 byte HTML response was returned as 5 MiB with success true. Injecting the no-follow client instead returned 302 without following. The search-oriented cap is unsuitable as-is for a complete evidence capture.

Run the probe from an environment with HTTPX and the project package installed (`python docs/archive/b2/probe.py`). To reproduce the exact reference runs, pass `--reference /path/to/pinned/feeds.py` and add `--with-jev` with JevCrawl 0.2.0 or the pinned upstream modules importable.

## Transport contract for implementation

- Register a logical collection run and reserve individual network attempts at the dispatch boundary. Share budgets across requests for robots, sitemaps, retries, redirects, and page or API fetches. Validate allowed scope before any new destination. Rate limits and robots checks are independent of relevance.
- Treat transport success, content validity, resource coverage and published recruitment assertions as separate decisions. Preserve complete captures, record failures and distinguish partial bodies from complete ones. No partial enumeration can establish absence.
- Make retries explicit, bounded and restricted to appropriate transient failures; treat access challenges and refusals as stops. Commit capture references and coverage before processing. Preserve response metadata, representation bytes, their hash and acquisition time; extracted text and rendered HTML are derived or separately captured artifacts.
- In browser mode count actual subrequests as well as navigations. Playwright route handlers alone may miss redirects and service-worker traffic. Disable service workers, constrain scope, and qualify a network-boundary accounting method with a local fixture. Until qualified, browser mode remains optional and disabled for a strict live budget.
- Persist authoritative records in PostgreSQL with content-addressed payload storage selected in B3. Use a simple deterministic scheduler and the same acquisition infrastructure for enumeration, monitoring and exploration.

The probe is intentionally not a production client. Its ledger is in-memory and single-process, the fixture only handles GET, robots parsing is a small illustrative check, there is no real rate-limiting, redirect-scope security, persistent retry/validator logic, browser, compressed-body decode limit or publication transaction test. Reuse the existing collection tests, add HTTP fixtures and qualify those invariants in the first vertical slice. No need for a second crawling research campaign.

## References

- [HTTPX compatibility and redirects](https://www.python-httpx.org/compatibility/)
- [Scrapy scheduler](https://docs.scrapy.org/en/latest/topics/scheduler.html), [downloader middleware](https://docs.scrapy.org/en/latest/topics/downloader-middleware.html), [AutoThrottle](https://docs.scrapy.org/en/latest/topics/autothrottle.html)
- [Crawlee BasicCrawler](https://crawlee.dev/python/api/class/BasicCrawler)
- [Playwright network routing](https://playwright.dev/python/docs/network), [route caveats](https://playwright.dev/python/docs/api/class-page#page-route)
- [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309), [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110)
