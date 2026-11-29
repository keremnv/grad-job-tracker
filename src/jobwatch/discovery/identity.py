"""M2 identity verification: official-careers-page-anchored, bidirectional, bounded and auditable.

A board's identity is established only by the employer's own web presence referencing the exact
ATS board. Two methods produce automatic-activation-grade evidence:

* ``owner_anchor``: the owner-recorded careers URL of a watchlist employer (``employers.careers_url``)
  is fetched (redirect chain preserved) and its same-site careers pages reference the board. If the
  recorded URL *is* an ATS board, it cannot authenticate itself; independent provenance is required.
* ``ats_declared_crawl`` (tier ``bidirectional``): the ATS declares the employer website (Ashby API
  ``companyWebsite``; Lever ``main-header-logo``; a Greenhouse hosted-board redirect, or ranked
  hosted-page links) and the official site, crawled within its registrable domain, links back to the
  exact board. The declared domain must also be consistent with the board/company name; a backlink
  from a name-inconsistent domain is ``ambiguous`` (an aggregator could link to anyone's board).

Weak results are explicit and never activation-grade: ``ats_declared`` (one-directional), ``ambiguous``,
``blocked``, ``transient_error``, ``rate_limited``. No headless rendering, challenge bypass or domain
guessing. A failed attempt says nothing about vacancies.

Everything here is pure except the injectable single-hop ``get_once`` transport.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
import time
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .. import feeds
from .directory_discovery import DiscoveryRateLimitError, _hosted_board_url, parse_retry_after

VERIFIER_VERSION = "identity-v2.0"
USER_AGENT = "PersonalGradJobWatch/0.1 (bounded employer identity verification; read-only)"
MAX_PAGES = 4
MAX_DEPTH = 2
MAX_REDIRECTS = 4
MAX_OFFICIAL_PAGE_BYTES = 1536 * 1024
MAX_HOSTED_PAGE_BYTES = 1536 * 1024
CHUNK = 64 * 1024
HOST_PAUSE_S = 0.5
SUPPORTED_BOARD_PROVIDERS = ("greenhouse", "ashby", "lever")
AUTO_TIERS = ("bidirectional", "owner_anchor")

# Third parties that must never be taken as an employer's official website.
THIRD_PARTY_DOMAINS = (
    "greenhouse.io", "greenhouse.com", "ashbyhq.com", "ashbyprd.com", "lever.co", "workable.com",
    "myworkdayjobs.com", "smartrecruiters.com", "bamboohr.com", "teamtailor.com", "recruitee.com",
    "linkedin.com", "twitter.com", "x.com", "facebook.com", "instagram.com", "youtube.com", "tiktok.com",
    "threads.net", "vimeo.com", "medium.com", "github.com", "wikipedia.org", "glassdoor.", "indeed.",
    "inc.com", "forbes.com", "crunchbase.com", "builtin.com", "wellfound.com", "angel.co", "otta.com",
    "welcometothejungle.com", "firststage.co", "notion.site", "typeform.com", "bit.ly", "google.com",
    "apple.com", "w3.org", "schema.org", "cloudfront.net", "cloudflare.com", "googleapis.com", "gstatic.com",
    "amazonaws.com", "hubspot.com", "hsforms.com",
)
_FILE_HOST_PREFIXES = ("files.", "cdn.", "static.", "assets.", "media.", "images.", "img.")
_ASSET_SUFFIXES = (".svg", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".css", ".js", ".woff", ".woff2", ".pdf",
                   ".doc", ".docx", ".zip", ".mp4", ".webp", ".xml", ".json")
_MULTI_LABEL_SUFFIXES = frozenset({
    "co.uk", "org.uk", "ac.uk", "gov.uk", "ltd.uk", "plc.uk", "me.uk", "net.uk", "com.au", "net.au", "org.au",
    "co.nz", "co.jp", "com.br", "co.in", "com.sg", "com.hk", "co.za", "com.cn", "co.il", "com.tr", "com.mx",
    "co.kr", "com.tw", "com.my", "com.ar", "com.pl",
})
_GENERIC_NAME_TOKENS = frozenset({
    "inc", "ltd", "llc", "llp", "plc", "gmbh", "group", "the", "and", "company", "co", "corp", "corporation",
    "capital", "technologies", "technology", "tech", "labs", "lab", "ai", "hq", "careers", "jobs", "job",
    "board", "uk", "global", "limited", "holdings", "partners", "international", "io", "app", "hiring",
})
_CAREERS_LINK = re.compile(r"career|jobs?\b|/jobs|join|vacanc|opportunit|open-roles|openings|work-with|hiring|positions",
                           re.I)
_ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a\s*>", re.I | re.S)
_HREF = re.compile(r"""\bhref\s*=\s*["']([^"'<>\s]+)["']""", re.I)
_CLASS = re.compile(r"""\bclass\s*=\s*["']([^"']*)["']""", re.I)
_TAGS = re.compile(r"<[^>]+>")
_LEVER_HEADER_STOP = re.compile(r"main-header-logo[^>]*>|</header\s*>", re.I)
_LEVER_LOGO_TAG = re.compile(r"<a\b[^>]*\bmain-header-logo\b[^>]*>", re.I)
_STRUCTURED_WEBSITE = re.compile(
    r'"(?:publicWebsite|companyWebsite|websiteUrl|homepageUrl)"\s*:\s*"(https?:\\?/\\?/[^"\\<>#\s]+(?:\\?/[^"\\<>#\s]*)*)"')
_BOARD_SLUG_STOP = frozenset({"embed", "v0", "v1", "api", "js", "job_board", "jobs", "static", "assets", "posting-api",
                              "postings", "job-board", "search", "apply", "careers", "en", "boards"})
_BOARD_REF_PATTERNS = (
    ("ashby", re.compile(r"api\.ashbyhq\.com/posting-api/job-board/([A-Za-z0-9][A-Za-z0-9_.-]{0,99})", re.I)),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9][A-Za-z0-9_.%-]{0,99})", re.I)),
    ("greenhouse", re.compile(r"greenhouse\.io/embed/job_board(?:/js)?\?(?:[^\"'<>\s]*?&(?:amp;)?)?for=([A-Za-z0-9_-]{1,100})", re.I)),
    ("greenhouse", re.compile(r"boards-api(?:\.eu)?\.greenhouse\.io/v1/boards/([A-Za-z0-9_-]{1,100})", re.I)),
    ("greenhouse", re.compile(r"(?:boards|job-boards)(\.eu)?\.greenhouse\.io/([A-Za-z0-9_-]{1,100})", re.I)),
    ("lever", re.compile(r"api(?:\.eu)?\.lever\.co/v0/postings/([A-Za-z0-9][A-Za-z0-9_.-]{0,99})", re.I)),
    ("lever", re.compile(r"jobs(\.eu)?\.lever\.co/([A-Za-z0-9][A-Za-z0-9_.-]{0,99})", re.I)),
)
_WORKDAY_REF = re.compile(r"([a-z0-9][a-z0-9-]{0,62})\.(wd[0-9]{1,3})\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?"
                          r"([A-Za-z0-9][A-Za-z0-9_-]{0,127})", re.I)


class BudgetExhausted(RuntimeError):
    """The run's request/byte budget is spent; the current attempt is abandoned, never recorded."""


class HostCoolingDown(RuntimeError):
    def __init__(self, host: str):
        super().__init__(f"host {host} is cooling down")
        self.host = host


@dataclass(frozen=True)
class RawResponse:
    status: int  # 0 = network failure
    body: bytes = b""
    location: str = ""
    retry_after: str | None = None
    challenge: bool = False
    truncated: bool = False


def default_get_once(url: str, *, max_bytes: int, stop_at: re.Pattern | None = None, timeout: int = 12) -> RawResponse:
    """One HTTP GET without following redirects, streaming up to ``max_bytes`` (early stop on ``stop_at``)."""

    class _NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = build_opener(_NoRedirect)
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
    try:
        with opener.open(req, timeout=timeout) as resp:
            buf = bytearray()
            truncated = False
            while len(buf) < max_bytes:
                chunk = resp.read(min(CHUNK, max_bytes - len(buf)))
                if not chunk:
                    break
                buf += chunk
                if stop_at is not None and stop_at.search(buf[-(len(chunk) + 512):].decode("utf-8", "replace")):
                    truncated = bool(resp.read(1))
                    break
            else:
                truncated = bool(resp.read(1))
            return RawResponse(resp.status, bytes(buf), truncated=truncated)
    except HTTPError as exc:
        headers = exc.headers or {}
        return RawResponse(exc.code, b"", location=headers.get("Location") or "", retry_after=headers.get("Retry-After"),
                           challenge=(headers.get("Cf-Mitigated") or "").strip().lower() == "challenge")
    except (URLError, TimeoutError, OSError, ValueError):
        return RawResponse(0)


@dataclass
class Budget:
    max_requests: int
    max_bytes: int
    requests: int = 0
    bytes: int = 0
    exhausted_reason: str = ""

    def charge(self) -> None:
        if self.requests >= self.max_requests:
            self.exhausted_reason = self.exhausted_reason or "max_requests"
            raise BudgetExhausted(self.exhausted_reason)
        if self.bytes >= self.max_bytes:
            self.exhausted_reason = self.exhausted_reason or "max_bytes"
            raise BudgetExhausted(self.exhausted_reason)
        self.requests += 1


@dataclass
class FetchResult:
    url: str
    final_url: str
    status: int
    text: str = ""
    bytes: int = 0
    truncated: bool = False
    challenge: bool = False
    chain: list = field(default_factory=list)
    unsafe_redirect: str = ""

    @property
    def ok(self) -> bool:
        return self.status == 200 and bool(self.text)

    @property
    def blocked(self) -> bool:
        return self.challenge or self.status in (401, 403, 451)

    @property
    def transient(self) -> bool:
        return self.status == 0 or self.status >= 500 or self.status in (408, 425)

    def page(self, depth: int = 0) -> dict:
        return {"url": self.url, "final_url": self.final_url, "http_status": self.status, "bytes": self.bytes,
                "truncated": self.truncated, "depth": depth, **({"challenge": True} if self.challenge else {})}


class Session:
    """Budgeted, cooldown-aware, per-host-polite fetching with explicit redirect chains."""

    def __init__(self, get_once: Callable = default_get_once, *, budget: Budget, cooldowns: dict | None = None,
                 pause: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 now: Callable[[], datetime] | None = None, host_pause_s: float = HOST_PAUSE_S):
        self.get_once = get_once
        self.budget = budget
        self.cooldowns = cooldowns if cooldowns is not None else {}  # host -> datetime until
        self.pause = pause
        self.clock = clock
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.host_pause_s = host_pause_s
        self._last: dict[str, float] = {}
        self.rate_limit_events: list[dict] = []

    def _polite(self, host: str) -> None:
        last = self._last.get(host)
        if last is not None and self.host_pause_s > 0:
            wait = self.host_pause_s - (self.clock() - last)
            if wait > 0:
                self.pause(wait)
        self._last[host] = self.clock()

    def fetch(self, url: str, *, max_bytes: int = MAX_OFFICIAL_PAGE_BYTES, stop_at: re.Pattern | None = None,
              follow_redirects: bool = True, max_redirects: int = MAX_REDIRECTS) -> FetchResult:
        chain: list[dict] = []
        current = url
        total = 0
        for _ in range(max_redirects + 1):
            host = (urlsplit(current).hostname or "").lower()
            until = self.cooldowns.get(host)
            if until is not None and until > self.now():
                raise HostCoolingDown(host)
            self.budget.charge()
            self._polite(host)
            raw = self.get_once(current, max_bytes=max_bytes, stop_at=stop_at)
            total += len(raw.body)
            self.budget.bytes += len(raw.body)
            if raw.status == 429:
                wait = parse_retry_after(raw.retry_after)
                self.rate_limit_events.append({"host": host, "retry_after_s": wait})
                raise DiscoveryRateLimitError(f"HTTP 429 from {host}", host=host, retry_after=wait)
            if raw.status in (301, 302, 303, 307, 308) and raw.location:
                target = urljoin(current, raw.location)
                chain.append({"url": current, "http_status": raw.status, "location": target})
                if not follow_redirects:
                    return FetchResult(url, target, raw.status, "", total, False, raw.challenge, chain)
                if not feeds.public_url(target):
                    return FetchResult(url, current, raw.status, "", total, False, raw.challenge, chain,
                                       unsafe_redirect=target)
                current = target
                continue
            return FetchResult(url, current, raw.status, raw.body.decode("utf-8", "replace") if raw.status == 200 else "",
                               total, raw.truncated, raw.challenge, chain)
        return FetchResult(url, current, 310, "", total, False, False, chain)  # too many redirects


# ---------------------------------------------------------------- pure helpers

def registrable_domain(host: str) -> str:
    host = (host or "").lower().strip(".")
    parts = host.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in _MULTI_LABEL_SUFFIXES:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def url_domain(url: str) -> str:
    try:
        return registrable_domain(urlsplit(url).hostname or "")
    except ValueError:
        return ""


def _is_third_party(host: str) -> bool:
    host = (host or "").lower().strip(".")
    labels = host.split(".")
    for d in THIRD_PARTY_DOMAINS:
        if d.endswith("."):  # brand across TLDs, e.g. "glassdoor." matches glassdoor.co.uk
            if any(lbl == d[:-1] for lbl in labels[:-1]):
                return True
        elif host == d or host.endswith("." + d):
            return True
    return False


def site_root(url: str) -> tuple[str, str]:
    """Normalise a declared website to its https origin. Returns (root_url, note) or ("", reason)."""
    try:
        u = urlsplit(url.strip())
    except (ValueError, AttributeError):
        return "", "invalid_url"
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or not host or u.username or u.password or u.port not in (None, 80, 443):
        return "", "invalid_url"
    if _is_third_party(host):
        return "", "third_party_link"
    if host.startswith(_FILE_HOST_PREFIXES) or (u.path or "").lower().endswith(_ASSET_SUFFIXES):
        return "", "non_html_asset"
    root = urlunsplit(("https", host, "/", "", ""))
    if not feeds.public_url(root):
        return "", "invalid_url"
    return root, ("upgraded_from_http" if u.scheme == "http" else "")


def _alnum(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def name_consistent(domain: str, board: str, company_hint: str = "") -> bool:
    """Is the registrable domain plausibly the board/company's own (not a third party)?"""
    label = _alnum(domain.split(".")[0]) if domain else ""
    if len(label) < 3:
        return False
    board_flat = _alnum(board)
    if label == board_flat or (len(label) >= 4 and label in board_flat) or (len(board_flat) >= 4 and board_flat in label):
        return True
    tokens = [t for t in re.split(r"[^a-z0-9]+", f"{board} {company_hint}".lower()) if len(t) >= 4 and t not in _GENERIC_NAME_TOKENS]
    hint_flat = _alnum(" ".join(t for t in re.split(r"[^a-z0-9]+", company_hint.lower()) if t and t not in _GENERIC_NAME_TOKENS))
    return any(t in label for t in tokens) or (len(hint_flat) >= 4 and (hint_flat in label or label in hint_flat))


def extract_board_refs(html: str) -> tuple[set[tuple[str, str, str]], set[str]]:
    """Exact ATS board references in a page: ({(provider, board_lower, region)}, {workday refs})."""
    refs: set[tuple[str, str, str]] = set()
    for provider, pattern in _BOARD_REF_PATTERNS:
        for m in pattern.finditer(html or ""):
            groups = m.groups()
            region = "eu" if len(groups) == 2 and groups[0] else "global"
            slug = groups[-1].split("%")[0].strip(".").lower()
            if slug and slug not in _BOARD_SLUG_STOP and feeds.BOARD.fullmatch(slug):
                refs.add((provider, slug, region))
    workday = {f"{t.lower()}.{i.lower()}.{s}" for t, i, s in _WORKDAY_REF.findall(html or "")}
    return refs, workday


def board_ref_from_url(url: str) -> tuple[str, str, str] | None:
    """If a URL is itself a hosted ATS board (or job on it), return its board reference."""
    refs, _ = extract_board_refs(url or "")
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return None
    if refs and _is_third_party(host):
        return sorted(refs)[0]
    return None


def _anchors(html: str):
    for m in _ANCHOR.finditer(html or ""):
        attrs, inner = m.group(1), m.group(2)
        href = _HREF.search(attrs)
        if not href:
            continue
        cls = _CLASS.search(attrs)
        yield href.group(1).replace("&amp;", "&"), (cls.group(1) if cls else ""), _TAGS.sub(" ", inner)


@dataclass(frozen=True)
class Candidate:
    url: str            # normalised https origin
    raw_url: str
    kind: str           # header_logo | hosted_link | structured
    note: str = ""


def website_candidates(provider: str, html: str, board: str, company_hint: str = "") -> tuple[list[Candidate], list[dict]]:
    """Ranked official-website candidates from a hosted ATS page, plus rejected links with reasons."""
    ranked: list[tuple[int, int, Candidate]] = []
    rejected: list[dict] = []
    seen: set[str] = set()
    for order, (href, cls, text) in enumerate(_anchors(html)):
        if not href.lower().startswith(("http://", "https://")):
            continue
        root, note = site_root(href)
        if not root:
            if len(rejected) < 20:
                rejected.append({"url": href[:300], "reason": note})
            continue
        if root in seen:
            continue
        seen.add(root)
        logo = "logo" in cls.lower() or "header" in cls.lower()
        kind = "header_logo" if logo else "hosted_link"
        named = name_consistent(url_domain(root), board, company_hint)
        ranked.append((0 if logo else 1, 0 if named else 1, Candidate(root, href, kind, note)))
    for m in _STRUCTURED_WEBSITE.finditer(html or ""):
        root, note = site_root(m.group(1).replace("\\/", "/"))
        if root and root not in seen:
            seen.add(root)
            ranked.append((2, 0 if name_consistent(url_domain(root), board, company_hint) else 1,
                           Candidate(root, m.group(1), "structured", note)))
    ranked.sort(key=lambda r: (r[1], r[0]))  # name-consistent first, then logo > link > structured
    return [c for _, _, c in ranked], rejected


def careers_links(html: str, base_url: str, domain: str) -> list[str]:
    out: list[tuple[int, str]] = []
    seen: set[str] = set()
    for href, _cls, text in _anchors(html):
        url = urljoin(base_url, href).split("#")[0]
        try:
            u = urlsplit(url)
        except ValueError:
            continue
        if u.scheme != "https" or registrable_domain(u.hostname or "") != domain:
            continue
        if (u.path or "").lower().endswith(_ASSET_SUFFIXES):
            continue
        hay = f"{u.path} {text}"
        if not _CAREERS_LINK.search(hay):
            continue
        key = urlunsplit(("https", (u.hostname or "").lower(), u.path or "/", u.query, ""))
        if key in seen:
            continue
        seen.add(key)
        out.append((0 if re.search(r"career|jobs|vacanc|open-roles|openings|positions", u.path, re.I) else 1, key))
    out.sort(key=lambda r: r[0])
    return [u for _, u in out]


# ---------------------------------------------------------------- attempts

@dataclass
class Attempt:
    method: str
    board_key: str | None
    anchor_kind: str = "none"
    anchor_url: str = ""
    redirect_chain: list = field(default_factory=list)
    pages: list = field(default_factory=list)
    outcome: str = "not_corroborated"
    tier: str = "none"
    reason_code: str = "not_corroborated"
    official_domain: str = ""
    evidence: dict = field(default_factory=dict)
    conflicts: list = field(default_factory=list)
    requests: int = 0
    bytes: int = 0
    started_at: datetime | None = None
    finished_at: datetime | None = None
    employer_id: int | None = None
    website: str = ""
    careers_url: str = ""
    cooldown: dict | None = None
    verifier_version: str = VERIFIER_VERSION

    def row(self) -> dict:
        return {k: getattr(self, k) for k in (
            "board_key", "employer_id", "verifier_version", "method", "anchor_kind", "anchor_url", "redirect_chain",
            "pages", "outcome", "tier", "reason_code", "official_domain", "evidence", "conflicts", "requests", "bytes",
            "started_at", "finished_at")}


@dataclass
class CrawlResult:
    pages: list = field(default_factory=list)
    chain: list = field(default_factory=list)
    found: dict | None = None
    refs: dict = field(default_factory=dict)        # (provider, board, region) -> first page url
    workday: dict = field(default_factory=dict)
    domain: str = ""
    blocked: int = 0
    transient: int = 0
    ok: int = 0


def crawl(session: Session, start_urls: list[str], *, target: tuple[str, str] | None, domain: str = "",
          max_pages: int = MAX_PAGES, max_depth: int = MAX_DEPTH) -> CrawlResult:
    """Breadth-first same-registrable-domain careers crawl, stopping at the first exact board reference.

    ``domain`` empty: adopt the registrable domain of the first page's final URL (owner-recorded redirects).
    """
    res = CrawlResult(domain=domain)
    queue: list[tuple[str, int]] = [(u, 0) for u in dict.fromkeys(start_urls) if u]
    visited: set[str] = set()
    while queue and len(res.pages) < max_pages:
        url, depth = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        f = session.fetch(url)
        page = f.page(depth)
        if f.chain:
            res.chain.extend(f.chain)
        final_domain = url_domain(f.final_url)
        if not res.domain and f.ok:
            res.domain = final_domain
        if f.unsafe_redirect:
            page["unsafe_redirect"] = f.unsafe_redirect[:300]
        if res.domain and final_domain != res.domain:
            page["offsite"] = True
            res.pages.append(page)
            # An official page that redirects to an exact ATS board is the employer pointing at it.
            ref = board_ref_from_url(f.final_url) if f.chain else None
            if ref is not None and url_domain(url) == res.domain:
                res.refs.setdefault(ref, url)
                if target is not None and (ref[0], ref[1]) == target:
                    res.found = {"board_ref": f"{ref[0]}:{ref[1]}", "page_url": url, "depth": depth,
                                 "via": "official_redirect", "redirect_to": f.final_url}
                    return res
            continue
        res.pages.append(page)
        if f.blocked:
            res.blocked += 1
            continue
        if not f.ok:
            if f.transient:
                res.transient += 1
            continue
        res.ok += 1
        refs, workday = extract_board_refs(f.text)
        for r in refs:
            res.refs.setdefault(r, f.final_url)
        for w in workday:
            res.workday.setdefault(w, f.final_url)
        if target is not None:
            hit = next((r for r in refs if (r[0], r[1]) == target), None)
            if hit:
                res.found = {"board_ref": f"{hit[0]}:{hit[1]}", "page_url": f.final_url, "depth": depth}
                return res
        if depth < max_depth:
            for link in careers_links(f.text, f.final_url, res.domain or final_domain):
                if link not in visited:
                    queue.append((link, depth + 1))
    return res


def _finish(attempt: Attempt, session: Session, start_req: int, start_bytes: int) -> Attempt:
    attempt.requests = session.budget.requests - start_req
    attempt.bytes = session.budget.bytes - start_bytes
    attempt.finished_at = session.now()
    return attempt


def _guarded(attempt: Attempt, session: Session, body: Callable[[], None]) -> Attempt:
    """Run an attempt body; translate 429/cooldown into explicit outcomes. Budget exhaustion propagates."""
    r0, b0 = session.budget.requests, session.budget.bytes
    attempt.started_at = session.now()
    try:
        body()
    except DiscoveryRateLimitError as exc:
        attempt.outcome, attempt.reason_code = "rate_limited", "http_429"
        attempt.cooldown = {"host": exc.host, "retry_after_s": exc.retry_after}
    except HostCoolingDown as exc:
        attempt.outcome, attempt.reason_code = "rate_limited", "host_cooling_down"
        attempt.evidence = {"host": exc.host}
    return _finish(attempt, session, r0, b0)


def _crawl_outcome(attempt: Attempt, res: CrawlResult, *, verified_tier: str, unverified_tier: str,
                   not_found_reason: str, target: tuple[str, str]) -> None:
    attempt.pages = res.pages
    attempt.redirect_chain = attempt.redirect_chain + res.chain
    attempt.official_domain = attempt.official_domain or res.domain
    other = sorted(f"{p}:{b}" for (p, b, _r) in res.refs if p == target[0] and b != target[1])
    if other:
        attempt.conflicts.append({"kind": "site_references_other_board", "boards": other[:10]})
    if res.workday:
        attempt.evidence["workday_refs"] = sorted(res.workday)[:10]
    if res.found:
        attempt.outcome, attempt.tier, attempt.reason_code = "verified", verified_tier, "board_referenced"
        attempt.evidence.update(res.found)
        attempt.careers_url = res.found["page_url"]
        return
    attempt.tier = unverified_tier
    if res.ok == 0 and res.blocked:
        attempt.outcome, attempt.reason_code = "blocked", "official_site_blocked"
    elif res.ok == 0 and (res.transient or not res.pages):
        attempt.outcome, attempt.reason_code = "transient_error", "official_site_unreachable"
    elif other:
        attempt.outcome, attempt.reason_code = "not_corroborated", "site_references_other_board"
    else:
        attempt.outcome, attempt.reason_code = "not_corroborated", not_found_reason


def verify_owner_anchor(session: Session, board: dict, employer: dict, *, max_pages: int = MAX_PAGES,
                        max_depth: int = MAX_DEPTH) -> Attempt:
    """The owner-recorded careers page of ``employer`` must reference ``board`` (provider, board)."""
    target = (board["provider"], board["board"].lower())
    careers_url = (employer.get("careers_url") or "").strip()
    attempt = Attempt("owner_anchor", board["board_key"], anchor_kind="owner_recorded", anchor_url=careers_url,
                      employer_id=employer.get("id"))

    def body():
        self_ref = board_ref_from_url(careers_url)
        if self_ref is not None:
            attempt.started_at = attempt.started_at or session.now()
            if (self_ref[0], self_ref[1]) == target:
                attempt.reason_code = "owner_url_is_board_needs_independent_provenance"
            else:
                attempt.reason_code = "owner_url_is_other_board"
                attempt.conflicts.append({"kind": "owner_url_is_other_board", "board": f"{self_ref[0]}:{self_ref[1]}"})
            attempt.outcome = "not_corroborated"
            return
        if not feeds.public_url(careers_url):
            attempt.outcome, attempt.reason_code = "not_corroborated", "owner_url_invalid"
            return
        res = crawl(session, [careers_url], target=target, domain="", max_pages=max_pages, max_depth=max_depth)
        _crawl_outcome(attempt, res, verified_tier="owner_anchor", unverified_tier="none",
                       not_found_reason="owner_careers_page_not_corroborated", target=target)
        attempt.website = f"https://{urlsplit(res.pages[0]['final_url']).hostname}/" if res.pages and res.ok else ""

    return _guarded(attempt, session, body)


def _declared_anchor(session: Session, board: dict) -> tuple[str, str, str, list, dict]:
    """Return (anchor_kind, anchor_url, careers_start, redirect_chain, notes) for the ATS-declared website."""
    provider, slug, region = board["provider"], board["board"], board.get("region") or "global"
    hint = board.get("company_hint") or ""
    notes: dict = {}
    if provider == "ashby":
        root, note = site_root(board.get("official_website") or "")
        if root:
            if note:
                notes["website_note"] = note
            return "ats_api_website", root, "", [], notes
        f = session.fetch(_hosted_board_url(provider, slug, region), max_bytes=MAX_HOSTED_PAGE_BYTES)
        notes["hosted_page"] = f.page()
        cands, rejected = website_candidates(provider, f.text, slug, hint) if f.ok else ([], [])
        notes["rejected_links"] = rejected
        c = next((c for c in cands if c.kind == "structured"), cands[0] if cands else None)
        return ("ats_api_website", c.url, "", [], notes) if c else ("none", "", "", [], notes)

    hosted = _hosted_board_url(provider, slug, region)
    if provider == "greenhouse":
        f = session.fetch(hosted, max_bytes=MAX_HOSTED_PAGE_BYTES, follow_redirects=False)
        notes["hosted_page"] = f.page()
        if f.chain and f.status in (301, 302, 303, 307, 308):
            location = f.chain[-1]["location"]
            loc_host = (urlsplit(location).hostname or "").lower()
            if feeds.public_url(location) and not _is_third_party(loc_host):
                root, note = site_root(location)
                if root:
                    if note:
                        notes["website_note"] = note
                    return "ats_redirect", root, location, f.chain, notes
            notes["redirect_rejected"] = location[:300]
            return "none", "", "", f.chain, notes
        if f.blocked:
            notes["hosted_blocked"] = True
        cands, rejected = website_candidates(provider, f.text, slug, hint) if f.ok else ([], [])
        notes["rejected_links"] = rejected
        named = [c for c in cands if name_consistent(url_domain(c.url), slug, hint)]
        pick = named[0] if named else (cands[0] if cands else None)
        if pick:
            notes["candidate_kind"] = pick.kind
            if pick.note:
                notes["website_note"] = pick.note
            return "ats_hosted_link", pick.url, "", [], notes
        return "none", "", "", [], notes

    # Lever: the employer website is the header logo link, which sits after very large inline CSS.
    f = session.fetch(hosted, max_bytes=MAX_HOSTED_PAGE_BYTES, stop_at=_LEVER_HEADER_STOP)
    notes["hosted_page"] = f.page()
    if f.blocked:
        notes["hosted_blocked"] = True
    if not f.ok:
        return "none", "", "", f.chain, notes
    tag = _LEVER_LOGO_TAG.search(f.text)
    href = _HREF.search(tag.group(0)) if tag else None
    if href:
        root, note = site_root(href.group(1).replace("&amp;", "&"))
        if root:
            if note:
                notes["website_note"] = note
            return "ats_header_link", root, "", f.chain, notes
        notes["header_logo_rejected"] = note or "self_link"
    else:
        notes["header_logo_missing"] = True
    # The logo links back to Lever (or is absent): rank the page's other links, which needs the whole page.
    full = session.fetch(hosted, max_bytes=MAX_HOSTED_PAGE_BYTES) if f.truncated else f
    cands, rejected = website_candidates(provider, full.text, slug, hint) if full.ok else ([], [])
    notes["rejected_links"] = rejected
    named = [c for c in cands if name_consistent(url_domain(c.url), slug, hint)]
    if named:
        if named[0].note:
            notes["website_note"] = named[0].note
        return "ats_hosted_link", named[0].url, "", f.chain, notes
    if full.truncated and not cands:
        notes["hosted_truncated_before_links"] = True
    return "none", "", "", f.chain, notes


def verify_ats_declared(session: Session, board: dict, *, max_pages: int = MAX_PAGES,
                        max_depth: int = MAX_DEPTH) -> Attempt:
    target = (board["provider"], board["board"].lower())
    attempt = Attempt("ats_declared_crawl", board["board_key"])

    def body():
        kind, root, careers_start, chain, notes = _declared_anchor(session, board)
        attempt.anchor_kind, attempt.anchor_url, attempt.redirect_chain = kind, (careers_start or root), list(chain)
        attempt.evidence["anchor_notes"] = notes
        hosted = notes.get("hosted_page") or {}
        if not root:
            attempt.pages = [hosted] if hosted else []
            if notes.get("hosted_blocked"):
                attempt.outcome, attempt.reason_code = "blocked", "hosted_board_blocked"
            elif hosted and (hosted.get("http_status") == 0 or (hosted.get("http_status") or 0) >= 500):
                attempt.outcome, attempt.reason_code = "transient_error", "hosted_board_unreachable"
            else:
                attempt.outcome, attempt.reason_code = "not_corroborated", "no_declared_website"
            return
        domain = url_domain(root)
        attempt.website = root
        attempt.official_domain = domain
        named = name_consistent(domain, board["board"], board.get("company_hint") or "")
        res = crawl(session, [careers_start, root], target=target, domain=domain, max_pages=max_pages, max_depth=max_depth)
        if hosted:
            res.pages.insert(0, {**hosted, "role": "hosted_board"})
        _crawl_outcome(attempt, res, verified_tier="bidirectional", unverified_tier="ats_declared",
                       not_found_reason="careers_not_corroborated", target=target)
        if attempt.outcome == "verified" and not named:
            attempt.outcome, attempt.tier, attempt.reason_code = "ambiguous", "ats_declared", "domain_name_mismatch"
            attempt.conflicts.append({"kind": "domain_name_mismatch", "domain": domain,
                                      "board": board["board"], "company_hint": board.get("company_hint") or ""})

    return _guarded(attempt, session, body)


def scan_employer(session: Session, employer: dict, *, max_pages: int = MAX_PAGES, max_depth: int = MAX_DEPTH) -> Attempt:
    """Employer-first discovery: every exact ATS board referenced by the owner-recorded careers pages."""
    careers_url = (employer.get("careers_url") or "").strip()
    attempt = Attempt("watchlist_scan", None, anchor_kind="owner_recorded", anchor_url=careers_url,
                      employer_id=employer.get("id"))

    def body():
        self_ref = board_ref_from_url(careers_url)
        if self_ref is not None:
            # A recorded ATS URL names a board (registry entry) but cannot authenticate it.
            attempt.outcome, attempt.reason_code = "scanned", "owner_url_is_ats_board"
            attempt.evidence = {"board_refs": [{"provider": self_ref[0], "board": self_ref[1], "region": self_ref[2],
                                                "page_url": careers_url, "self_referential": True}]}
            return
        if not feeds.public_url(careers_url):
            attempt.outcome, attempt.reason_code = "not_corroborated", "owner_url_invalid"
            return
        res = crawl(session, [careers_url], target=None, domain="", max_pages=max_pages, max_depth=max_depth)
        attempt.pages, attempt.redirect_chain, attempt.official_domain = res.pages, res.chain, res.domain
        refs = [{"provider": p, "board": b, "region": r, "page_url": u, "self_referential": False}
                for (p, b, r), u in sorted(res.refs.items()) if p in SUPPORTED_BOARD_PROVIDERS]
        attempt.evidence = {"board_refs": refs[:25]}
        if res.workday:
            attempt.evidence["unsupported_refs"] = sorted(f"workday:{w}" for w in res.workday)[:10]
        if res.ok == 0 and res.blocked:
            attempt.outcome, attempt.reason_code = "blocked", "official_site_blocked"
        elif res.ok == 0:
            attempt.outcome, attempt.reason_code = "transient_error", "official_site_unreachable"
        else:
            attempt.outcome, attempt.reason_code = "scanned", ("board_refs_found" if refs else "no_board_refs")

    return _guarded(attempt, session, body)
