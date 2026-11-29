"""Offline M2 identity verification tests: reproduced Lever/Greenhouse/Ashby failures, tiers, retries, budgets."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shlex
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import io
from contextlib import redirect_stdout
import unittest

from jobwatch.discovery import directory_discovery as dd
from jobwatch.discovery import identity as idv
from jobwatch.postgres import identity_verification as iv
from jobwatch.postgres.auto_activation import effective_identity, identity_gate_reasons

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'infra/aws/scripts'))
import run_operation  # noqa: E402

NOW = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)


class FakeWeb:
    """Single-hop fake transport: url -> RawResponse | (status, html) | (status, html, headers)."""

    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def __call__(self, url, *, max_bytes, stop_at=None):
        self.calls.append(url)
        page = self.pages.get(url)
        if page is None:
            return idv.RawResponse(404)
        if isinstance(page, idv.RawResponse):
            return page
        status, body, *rest = page
        headers = rest[0] if rest else {}
        if status in (301, 302, 303, 307, 308):
            return idv.RawResponse(status, b"", location=headers["Location"])
        if status == 429:
            return idv.RawResponse(429, retry_after=headers.get("Retry-After"))
        raw = body.encode()
        truncated = False
        if stop_at is not None:
            m = stop_at.search(body)
            if m:
                cut = len(body[:m.end()].encode()) + 64
                truncated = cut < len(raw)
                raw = raw[:cut]
        if len(raw) > max_bytes:
            raw, truncated = raw[:max_bytes], True
        return idv.RawResponse(status, raw if status == 200 else b"", truncated=truncated)


def session(web, **kw):
    budget = idv.Budget(max_requests=kw.pop("max_requests", 50), max_bytes=kw.pop("max_bytes", 64 * 1024 * 1024))
    return idv.Session(web, budget=budget, pause=lambda _: None, host_pause_s=0, now=lambda: NOW, **kw)


def board(provider, slug, **extra):
    return {"board_key": f"{provider}:{slug.lower()}", "provider": provider, "board": slug, "region": "global",
            "company_hint": extra.pop("company_hint", slug), "official_website": extra.pop("official_website", ""), **extra}


LEVER_CSS = "<style>" + ".x{color:red}" * 60000 + "</style>"  # ~780 KB of inline CSS, as on jobs.lever.co


class LeverTests(unittest.TestCase):
    def kpler_page(self):
        return ("<html><head>" + LEVER_CSS + "</head><body><div class='main-header page-full-width section-wrapper'>"
                "<a href=\"https://www.kpler.com/\" class=\"main-header-logo\"><img alt='Kpler logo'></a></div>"
                "<div class='postings'>jobs…</div></body></html>")

    def test_header_logo_beyond_legacy_512kb_cap_is_found(self):
        page = self.kpler_page()
        self.assertGreater(page.index("main-header-logo"), dd.MAX_SITE_BYTES)
        # The observed production failure: the legacy extractor sees nothing in the 512 KB prefix.
        self.assertEqual(dd._extract_official_website_from_hosted_html(page[:dd.MAX_SITE_BYTES]), "")
        web = FakeWeb({
            "https://jobs.lever.co/kpler": (200, page),
            "https://www.kpler.com/": (200, "<a href='/company/careers'>Careers</a>"),
            "https://www.kpler.com/company/careers": (200, "<a href='https://jobs.lever.co/kpler'>Open roles</a>"),
        })
        s = session(web)
        a = idv.verify_ats_declared(s, board("lever", "kpler", company_hint="Kpler"))
        self.assertEqual((a.outcome, a.tier, a.anchor_kind), ("verified", "bidirectional", "ats_header_link"))
        self.assertEqual(a.evidence["page_url"], "https://www.kpler.com/company/careers")
        self.assertEqual(a.evidence["board_ref"], "lever:kpler")
        self.assertEqual(a.official_domain, "kpler.com")
        hosted = a.pages[0]
        self.assertEqual(hosted["role"], "hosted_board")
        self.assertLess(hosted["bytes"], len(page.encode()))  # streamed only up to the header

    def test_self_logo_falls_back_to_named_http_link_upgraded_to_https(self):
        page = ("<html><head>" + LEVER_CSS + "</head><body><a href=\"https://jobs.lever.co/apolloresearch\" "
                "class=\"main-header-logo\"><img></a><div>postings</div>"
                "<a href=\"http://www.apolloresearch.ai\">Apollo Research Home Page</a></body></html>")
        web = FakeWeb({
            "https://jobs.lever.co/apolloresearch": (200, page),
            "https://www.apolloresearch.ai/": (200, "<a href='/careers'>Careers</a>"),
            "https://www.apolloresearch.ai/careers": (200, "<div id='app'></div><script src='/app.js'></script>"),
        })
        a = idv.verify_ats_declared(session(web), board("lever", "apolloresearch", company_hint="Apollo Research"))
        self.assertEqual((a.outcome, a.tier, a.reason_code), ("not_corroborated", "ats_declared", "careers_not_corroborated"))
        self.assertEqual(a.anchor_kind, "ats_hosted_link")
        self.assertEqual(a.anchor_url, "https://www.apolloresearch.ai/")
        self.assertEqual(a.evidence["anchor_notes"]["website_note"], "upgraded_from_http")
        self.assertEqual(a.evidence["anchor_notes"]["header_logo_rejected"], "third_party_link")
        self.assertNotIn("http://www.apolloresearch.ai/", web.calls)  # never fetched over plain HTTP


class GreenhouseTests(unittest.TestCase):
    def test_hosted_board_redirect_is_kept_and_corroborated(self):
        web = FakeWeb({
            "https://job-boards.greenhouse.io/squarepointcapital":
                (302, "", {"Location": "https://www.squarepoint-capital.com/open-opportunities"}),
            "https://www.squarepoint-capital.com/open-opportunities":
                (200, "<div id='grnhse_app'></div><script src='https://boards.greenhouse.io/embed/job_board/js?for=squarepointcapital'></script>"),
        })
        a = idv.verify_ats_declared(session(web), board("greenhouse", "squarepointcapital", company_hint="Squarepoint Capital"))
        self.assertEqual((a.outcome, a.tier, a.anchor_kind), ("verified", "bidirectional", "ats_redirect"))
        self.assertEqual(a.anchor_url, "https://www.squarepoint-capital.com/open-opportunities")
        self.assertEqual(a.redirect_chain[0], {"url": "https://job-boards.greenhouse.io/squarepointcapital", "http_status": 302,
                                               "location": "https://www.squarepoint-capital.com/open-opportunities"})
        self.assertEqual(a.evidence["page_url"], "https://www.squarepoint-capital.com/open-opportunities")

    def test_redirect_without_backlink_stays_one_directional(self):
        web = FakeWeb({
            "https://job-boards.greenhouse.io/stepstone": (302, "", {"Location": "https://www.stepstonegroup.com/current-opportunities/"}),
            "https://www.stepstonegroup.com/current-opportunities/": (200, "<div id='root'></div>"),
            "https://www.stepstonegroup.com/": (200, "<p>Home</p>"),
        })
        a = idv.verify_ats_declared(session(web), board("greenhouse", "stepstone", company_hint="stepstone"))
        self.assertEqual((a.outcome, a.tier), ("not_corroborated", "ats_declared"))
        self.assertEqual(a.redirect_chain[0]["http_status"], 302)

    def test_wrong_first_links_are_rejected_and_named_domain_preferred(self):
        html = ("<a href='https://www.inc.com/best-workplaces/2023'>Best workplaces</a>"
                "<a href='https://files.bakerhicks.com/production/files/Policy.pdf?dm=1'>AI policy</a>"
                "<a href='https://www.rubrik.com/search-results?searchTerm=backup'>Search</a>"
                "<a href='https://www.glassdoor.co.uk/rubrik'>Reviews</a>")
        cands, rejected = idv.website_candidates("greenhouse", html, "rubrik", "Rubrik Job Board")
        self.assertEqual([c.url for c in cands], ["https://www.rubrik.com/"])
        self.assertEqual({r["reason"] for r in rejected}, {"third_party_link", "non_html_asset"})

    def test_backlink_from_name_inconsistent_domain_is_ambiguous(self):
        web = FakeWeb({
            "https://job-boards.greenhouse.io/platformsh": (200, "<a class='logo' href='https://developer.upsun.com/'>Home</a>"),
            "https://developer.upsun.com/": (200, "<a href='https://job-boards.greenhouse.io/platformsh'>Jobs</a>"),
        })
        a = idv.verify_ats_declared(session(web), board("greenhouse", "platformsh", company_hint="platformsh"))
        self.assertEqual((a.outcome, a.tier, a.reason_code), ("ambiguous", "ats_declared", "domain_name_mismatch"))
        self.assertEqual(a.conflicts[-1]["kind"], "domain_name_mismatch")
        self.assertEqual(a.evidence["page_url"], "https://developer.upsun.com/")  # evidence retained, not discarded


class AshbyTests(unittest.TestCase):
    PAGES = {
        "https://wayve.ai/": (200, "<nav><a href='/careers/'>Careers</a><a href='/about/'>About</a></nav>"),
        "https://wayve.ai/careers/": (200, "<a href='/careers/people/'>Our people</a><a href='/careers/join-us/'>Join us</a>"),
        "https://wayve.ai/careers/people/": (200, "<p>people</p>"),
        "https://wayve.ai/careers/join-us/": (200, "<a href='https://jobs.ashbyhq.com/wayve'>See all roles</a>"),
    }

    def test_careers_page_at_depth_two_verifies(self):
        web = FakeWeb(dict(self.PAGES))
        a = idv.verify_ats_declared(session(web), board("ashby", "wayve", company_hint="Wayve", official_website="https://wayve.ai/"))
        self.assertEqual((a.outcome, a.tier, a.anchor_kind), ("verified", "bidirectional", "ats_api_website"))
        self.assertEqual(a.evidence["page_url"], "https://wayve.ai/careers/join-us/")
        self.assertEqual(a.evidence["depth"], 2)
        self.assertLessEqual(len(a.pages), idv.MAX_PAGES)

    def test_official_page_redirecting_to_the_exact_board_corroborates(self):
        web = FakeWeb({
            "https://wayve.ai/": (200, "<a href='/careers/join-us/'>Join us</a>"),
            "https://wayve.ai/careers/join-us/": (302, "", {"Location": "https://jobs.ashbyhq.com/wayve"}),
            "https://jobs.ashbyhq.com/wayve": (200, "<div>roles</div>"),
        })
        a = idv.verify_ats_declared(session(web), board("ashby", "wayve", official_website="https://wayve.ai/"))
        self.assertEqual((a.outcome, a.tier), ("verified", "bidirectional"))
        self.assertEqual(a.evidence["via"], "official_redirect")
        self.assertEqual(a.evidence["page_url"], "https://wayve.ai/careers/join-us/")
        self.assertEqual(a.redirect_chain[0]["location"], "https://jobs.ashbyhq.com/wayve")

    def test_official_redirect_to_a_different_board_does_not_corroborate(self):
        web = FakeWeb({
            "https://acme.example/": (200, "<a href='/careers'>Careers</a>"),
            "https://acme.example/careers": (302, "", {"Location": "https://jobs.ashbyhq.com/acme-holdings"}),
            "https://jobs.ashbyhq.com/acme-holdings": (200, "x"),
        })
        a = idv.verify_ats_declared(session(web), board("ashby", "acme", official_website="https://acme.example/"))
        self.assertEqual((a.outcome, a.reason_code), ("not_corroborated", "site_references_other_board"))

    def test_legacy_checker_missed_the_same_site(self):
        def get_bytes(url, **kw):
            st, body = self.PAGES.get(url, (404, ""))
            return st, body.encode(), url
        legacy = dd.verify_board_identity("ashby", "wayve", hosted_website="https://wayve.ai/", get_bytes=get_bytes)
        self.assertEqual(legacy.status, "hosted_link_only")

    def test_page_and_depth_limits_bound_the_crawl(self):
        pages = {"https://acme.example/": (200, "".join(f"<a href='/careers/{i}'>Careers {i}</a>" for i in range(20)))}
        for i in range(20):
            pages[f"https://acme.example/careers/{i}"] = (200, f"<a href='/careers/{i}/jobs'>jobs</a>")
        web = FakeWeb(pages)
        a = idv.verify_ats_declared(session(web), board("ashby", "acme", official_website="https://acme.example/"))
        self.assertEqual(a.outcome, "not_corroborated")
        self.assertEqual(len(web.calls), idv.MAX_PAGES)
        self.assertTrue(all(p["depth"] <= idv.MAX_DEPTH for p in a.pages))


class OwnerAnchorTests(unittest.TestCase):
    def test_official_careers_page_embedding_the_board_verifies(self):
        web = FakeWeb({"https://healf.com/pages/careers": (200, "<iframe src='https://jobs.ashbyhq.com/healf/embed'></iframe>")})
        a = idv.verify_owner_anchor(session(web), board("ashby", "healf"), {"id": 7, "careers_url": "https://healf.com/pages/careers"})
        self.assertEqual((a.outcome, a.tier, a.employer_id), ("verified", "owner_anchor", 7))
        self.assertEqual(a.official_domain, "healf.com")

    def test_recorded_url_that_is_the_board_cannot_authenticate_itself(self):
        web = FakeWeb({})
        a = idv.verify_owner_anchor(session(web), board("ashby", "bloxd"), {"id": 8, "careers_url": "https://jobs.ashbyhq.com/bloxd"})
        self.assertEqual((a.outcome, a.tier, a.reason_code),
                         ("not_corroborated", "none", "owner_url_is_board_needs_independent_provenance"))
        self.assertEqual(web.calls, [])

    def test_owner_redirect_chain_is_preserved(self):
        web = FakeWeb({
            "https://www.bjss.com/careers": (301, "", {"Location": "https://www.cgi.com/uk/en-gb/careers"}),
            "https://www.cgi.com/uk/en-gb/careers": (200, "<a href='https://jobs.lever.co/cgi-uk'>Roles</a>"),
        })
        a = idv.verify_owner_anchor(session(web), board("lever", "cgi-uk"), {"id": 9, "careers_url": "https://www.bjss.com/careers"})
        self.assertEqual(a.outcome, "verified")
        self.assertEqual(a.redirect_chain[0]["location"], "https://www.cgi.com/uk/en-gb/careers")
        self.assertEqual(a.official_domain, "cgi.com")

    def test_watchlist_scan_finds_boards_independently_of_directories(self):
        web = FakeWeb({"https://wise.jobs/": (200, "<a href='https://boards.greenhouse.io/embed/job_board?for=wise'>x</a>"
                                                   "<a href='https://lbg.wd3.myworkdayjobs.com/en-GB/LBG_Careers'>y</a>")})
        a = idv.scan_employer(session(web), {"id": 3, "careers_url": "https://wise.jobs/"})
        self.assertEqual((a.outcome, a.reason_code), ("scanned", "board_refs_found"))
        self.assertEqual([(r["provider"], r["board"]) for r in a.evidence["board_refs"]], [("greenhouse", "wise")])
        self.assertEqual(a.evidence["unsupported_refs"], ["workday:lbg.wd3.LBG_Careers"])


class BoundsAndRefsTests(unittest.TestCase):
    def test_board_refs_are_exact_not_substrings(self):
        refs, _ = idv.extract_board_refs("https://job-boards.greenhouse.io/wiseguys https://jobs.ashbyhq.com/healf/embed "
                                         "https://boards.greenhouse.io/embed/job_board?for=dvtrading https://jobs.eu.lever.co/kpler/1")
        self.assertEqual(refs, {("greenhouse", "wiseguys", "global"), ("ashby", "healf", "global"),
                                ("greenhouse", "dvtrading", "global"), ("lever", "kpler", "eu")})
        self.assertNotIn(("greenhouse", "wise", "global"), refs)

    def test_third_party_matching_is_by_domain_not_substring(self):
        self.assertFalse(idv._is_third_party("netflix.com"))
        self.assertTrue(idv._is_third_party("uk.glassdoor.co.uk"))
        self.assertTrue(idv._is_third_party("www.x.com"))

    def test_429_sets_cooldown_and_later_requests_to_the_host_are_not_sent(self):
        web = FakeWeb({"https://acme.example/careers": (429, "", {"Retry-After": "120"})})
        s = session(web)
        a = idv.verify_owner_anchor(s, board("ashby", "acme"), {"id": 1, "careers_url": "https://acme.example/careers"})
        self.assertEqual((a.outcome, a.reason_code), ("rate_limited", "http_429"))
        self.assertEqual(a.cooldown, {"host": "acme.example", "retry_after_s": 120.0})
        s.cooldowns["acme.example"] = NOW + timedelta(minutes=2)
        b = idv.verify_owner_anchor(s, board("ashby", "acme2"), {"id": 1, "careers_url": "https://acme.example/jobs"})
        self.assertEqual((b.outcome, b.reason_code, b.requests), ("rate_limited", "host_cooling_down", 0))
        self.assertEqual(len(web.calls), 1)

    def test_budget_exhaustion_abandons_the_attempt(self):
        web = FakeWeb({"https://acme.example/": (200, "<a href='/careers'>c</a>"), "https://acme.example/careers": (200, "x")})
        s = session(web, max_requests=1)
        with self.assertRaises(idv.BudgetExhausted):
            idv.verify_ats_declared(s, board("ashby", "acme", official_website="https://acme.example/"))
        self.assertEqual(s.budget.exhausted_reason, "max_requests")


def att(outcome, tier="none", reason="careers_not_corroborated", method="ats_declared_crawl", **kw):
    a = idv.Attempt(method, "ashby:x", outcome=outcome, tier=tier, reason_code=reason, **kw)
    return a


class RetrySchedulingTests(unittest.TestCase):
    def test_not_corroborated_backs_off_then_escalates_with_review(self):
        prev = {"identity_status": "not_checked", "identity_failure_streak": 0}
        days = []
        for _ in range(3):
            st = iv.next_state(prev, att("not_corroborated", "ats_declared"), NOW)
            prev = {**prev, **{k: v for k, v in st.items() if k != "open_review"}}
            days.append(st["identity_next_attempt_at"] and (st["identity_next_attempt_at"] - NOW).days)
        self.assertEqual(days, [14, 30, None])
        self.assertEqual((prev["identity_status"], st["open_review"]), ("escalated", True))

    def test_no_declared_website_exhausts_without_review(self):
        prev = {"identity_status": "not_checked", "identity_failure_streak": 2}
        st = iv.next_state(prev, att("not_corroborated", "none", "no_declared_website"), NOW)
        self.assertEqual((st["identity_status"], st["open_review"], st["identity_next_attempt_at"]), ("exhausted", False, None))

    def test_transient_errors_retry_quickly_then_exhaust(self):
        prev = {"identity_status": "not_checked", "identity_failure_streak": 0}
        seen = []
        for _ in range(4):
            st = iv.next_state(prev, att("transient_error", reason="official_site_unreachable"), NOW)
            prev = {**prev, **{k: v for k, v in st.items() if k != "open_review"}}
            seen.append(st["identity_next_attempt_at"] and (st["identity_next_attempt_at"] - NOW).days)
        self.assertEqual(seen, [1, 3, 7, None])
        self.assertEqual(prev["identity_status"], "exhausted")

    def test_verified_schedules_reverification_and_rate_limit_follows_cooldown(self):
        st = iv.next_state({}, att("verified", "bidirectional", "board_referenced"), NOW)
        self.assertEqual((st["identity_status"], (st["identity_next_attempt_at"] - NOW).days), ("verified_official_link", 90))
        until = NOW + timedelta(hours=2)
        st = iv.next_state({"identity_status": "not_checked", "identity_failure_streak": 1}, att("rate_limited", reason="http_429"),
                           NOW, cooldown_until=until)
        self.assertEqual(st["identity_next_attempt_at"], until)
        self.assertNotIn("identity_failure_streak", st)  # 429s never count toward exhaustion

    def test_previously_verified_board_is_never_downgraded_automatically(self):
        prev = {"identity_status": "verified_official_link", "identity_tier": "bidirectional", "identity_failure_streak": 0}
        st = iv.next_state(prev, att("not_corroborated", "ats_declared"), NOW)
        self.assertNotIn("identity_status", st)
        self.assertEqual(st["identity_reason"], "reverification_not_corroborated")
        st = iv.next_state(prev, att("ambiguous", "ats_declared", "domain_name_mismatch"), NOW)
        self.assertNotIn("identity_status", st)
        self.assertTrue(st["open_review"])

    def test_decisive_attempt_prefers_verified_owner_anchor(self):
        a = att("not_corroborated", method="owner_anchor")
        b = att("verified", "bidirectional", "board_referenced")
        c = att("verified", "owner_anchor", "board_referenced", method="owner_anchor")
        self.assertIs(iv.choose_decisive([a, b, c]), c)
        self.assertIs(iv.choose_decisive([a, b]), b)


class EmployerResolutionTests(unittest.TestCase):
    EMPLOYERS = [{"id": 1, "slug": "acme", "careers_url": "https://www.acme.example/careers"},
                 {"id": 2, "slug": "globex", "careers_url": "https://globex.com/jobs"},
                 {"id": 3, "slug": "initech", "careers_url": None},
                 {"id": 4, "slug": "bloxd", "careers_url": "https://jobs.ashbyhq.com/bloxd"}]

    def resolve(self, b, domain, method="ats_declared_crawl", employer_id=None, linked=None):
        a = att("verified", "bidirectional", "board_referenced", method=method, official_domain=domain, employer_id=employer_id)
        return iv.resolve_employer(b, a, self.EMPLOYERS, linked or {})

    def test_same_domain_links_to_one_employer(self):
        self.assertEqual(self.resolve(board("greenhouse", "acmejobs", company_hint="Acme Jobs"), "acme.example"), (1, None))

    def test_name_alone_never_links(self):
        emp, conflict = self.resolve(board("greenhouse", "globex", company_hint="Globex"), "globex.io")
        self.assertIsNone(emp)
        self.assertEqual(conflict["kind"], "employer_slug_domain_conflict")
        emp, conflict = self.resolve(board("lever", "initech", company_hint="Initech"), "initech.com")
        self.assertEqual(conflict["kind"], "employer_slug_unverifiable")

    def test_two_employers_claiming_a_domain_is_ambiguous(self):
        emp, conflict = self.resolve(board("ashby", "acme-uk"), "acme.example", linked={"acme.example": {9}})
        self.assertEqual(conflict["kind"], "multiple_employers_for_domain")

    def test_recorded_board_url_identifies_employer_only_after_independent_verification(self):
        self.assertEqual(self.resolve(board("ashby", "bloxd", company_hint="Bloxd"), "bloxd.io"), (4, None))

    def test_ats_careers_url_gives_no_domain_and_owner_anchor_links_directly(self):
        self.assertEqual(iv._employer_domain(self.EMPLOYERS[3]), "")
        self.assertEqual(self.resolve(board("ashby", "x"), "x.com", method="owner_anchor", employer_id=4), (4, None))
        self.assertEqual(self.resolve(board("ashby", "newco", company_hint="NewCo"), "newco.io"), (None, None))


class GateTests(unittest.TestCase):
    BASE = {"careers_url": "https://acme.example/careers", "identity_evidence": "x"}

    def test_only_strong_tiers_or_owner_confirmation_pass(self):
        cases = [
            ({"identity_status": "verified_official_link", "identity_tier": "bidirectional"}, "automatic", []),
            ({"identity_status": "verified_owner_anchor", "identity_tier": "owner_anchor"}, "automatic", []),
            ({"identity_status": "hosted_link_only", "identity_tier": "ats_declared"}, "none", ["identity_weak_ats_declared"]),
            ({"identity_status": "escalated", "identity_tier": "ats_declared", "identity_review_open": True}, "none",
             ["identity_review_open", "identity_escalated"]),
            ({"identity_status": "exhausted", "identity_tier": "none"}, "none", ["identity_exhausted"]),
            ({"identity_status": "escalated", "identity_tier": "ats_declared", "identity_owner_decision": "confirm"}, "owner_confirmed", []),
            ({"identity_status": "verified_official_link", "identity_tier": "bidirectional", "identity_owner_decision": "reject"},
             "owner_rejected", ["identity_owner_rejected"]),
            # a verified status with a weak tier (e.g. hand-edited) is not enough
            ({"identity_status": "verified_official_link", "identity_tier": "ats_declared"}, "none", []),
            # legacy rows (pre-0016 writers) carry the bidirectional check in identity_status alone
            ({"identity_status": "verified_official_link", "identity_tier": "none"}, "automatic", []),
        ]
        for extra, eff, must in cases:
            b = {**self.BASE, **extra}
            self.assertEqual(effective_identity(b), eff, extra)
            reasons = identity_gate_reasons(b)
            for r in must:
                self.assertIn(r, reasons, extra)
            self.assertEqual(not reasons, eff in ("automatic", "owner_confirmed"), (extra, reasons))

    def test_owner_confirmation_can_supply_the_careers_url(self):
        b = {"identity_status": "escalated", "identity_tier": "ats_declared", "identity_owner_decision": "confirm",
             "careers_url": "", "identity_owner_evidence_url": "https://acme.example/careers", "identity_evidence": ""}
        self.assertEqual(identity_gate_reasons(b), [])


class OperationTests(unittest.TestCase):
    def test_identity_verify_summary_is_allowlisted_and_probe_no_longer_verifies(self):
        with TemporaryDirectory() as d:
            config = Path(d) / "aws.json"
            config.write_text(json.dumps({"region": "eu-north-1", "log_group": "g", "log_stream": "s"}))
            seen = []

            def run(args, **kwargs):
                seen.append(args)
                payload = {"attempts": 12, "boards_verified": 3, "outcomes": {"verified": 3, "Bad Key": 1},
                           "scan_outcomes": {"watchlist_scan:board_refs_found": 2, "x:<script>": 1},
                           "budget_exhausted": "max_bytes", "queue_remaining": {"boards": 30},
                           "results": [{"board_key": "secret"}], "dry_run": False}
                return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")
            out = io.StringIO()
            with redirect_stdout(out):
                run_operation.run("identity-verify", config_path=config, run_command=run)
            summary = json.loads(out.getvalue())
            cmd = next(c for c in seen if "jobwatch.postgres.identity_verification" in c)
            self.assertNotIn("--dry-run", cmd)
            self.assertEqual(summary["outcomes"], {"verified": 3})
            self.assertEqual(summary["scan_outcomes"], {"watchlist_scan:board_refs_found": 2})
            self.assertEqual(summary["budget_exhausted"], "max_bytes")
            self.assertNotIn("results", summary)
            with redirect_stdout(io.StringIO()):
                run_operation.run("discover-probe", config_path=config, run_command=run)
            probe = next(c for c in seen if "jobwatch.postgres.directory_discovery" in c)
            self.assertEqual(probe[probe.index("--verify-limit") + 1], "0")

    def test_unit_uses_collector_role(self):
        unit = (ROOT / "infra/aws/systemd/jobwatch-identity-verify.service").read_text()
        line = next(v for v in unit.splitlines() if v.startswith("Environment=") and "JOBWATCH_DATABASE_URL" in v)
        assignments = dict(v.split("=", 1) for v in shlex.split(line[len("Environment="):]))
        self.assertEqual(assignments["JOBWATCH_DATABASE_URL"], "host=/run/jobwatch-postgresql dbname=jobwatch user=jobwatch_collector")
        self.assertIn("User=jobwatch-collector", unit)
        timer = (ROOT / "infra/aws/systemd/jobwatch-identity-verify.timer").read_text()
        self.assertIn("04:20:00", timer)


if __name__ == "__main__":
    unittest.main()
