"""Disposable PostgreSQL 17 tests for M2 identity verification (migration 0016)."""
from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

import psycopg

from jobwatch.discovery import identity as idv
from jobwatch.postgres.auto_activation import AutoActivationPolicy, stage_auto_candidates
from jobwatch.postgres.identity_verification import run_identity_cycle
from jobwatch.postgres.owner_tools import execute_recipe, OwnerError
from support import DatabaseTest, actor

NOW = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)


class FakeWeb:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def __call__(self, url, *, max_bytes, stop_at=None):
        self.calls.append(url)
        page = self.pages.get(url)
        if page is None:
            return idv.RawResponse(404)
        status, body, *rest = page
        headers = rest[0] if rest else {}
        if status in (301, 302):
            return idv.RawResponse(status, location=headers["Location"])
        if status == 429:
            return idv.RawResponse(429, retry_after=headers.get("Retry-After"))
        return idv.RawResponse(status, body.encode()[:max_bytes] if status == 200 else b"")


class IdentityVerificationPgTests(DatabaseTest):
    def owner(self):
        return self.target.connect("jobwatch_owner")

    def collector(self):
        return self.target.connect("jobwatch_collector")

    def make_employer(self, slug, careers_url, name=None):
        with self.owner() as conn, conn.transaction():
            actor(conn, "owner:test")
            return conn.execute("INSERT INTO jobwatch.employers(slug,name,careers_url) VALUES (%s,%s,%s) RETURNING id",
                                (slug, name or slug.title(), careers_url)).fetchone()["id"]

    def board(self, provider, slug, **kw):
        cols = {"board_key": f"{provider}:{slug.lower()}", "provider": provider, "board": slug,
                "company_hint": kw.pop("company_hint", slug.title()), "directory_sources": ["ats-scrapers:test"],
                "probe_status": "active_uk_relevant", "priority_vacancies": 2, "review_vacancies": 1,
                "uk_vacancies": 3, "total_vacancies": 5, **kw}
        with self.collector() as conn, conn.transaction():
            conn.execute("INSERT INTO jobwatch.discovered_boards(" + ",".join(cols) + ") VALUES ("
                         + ",".join(["%s"] * len(cols)) + ")", list(cols.values()))
        return cols["board_key"]

    def cycle(self, web, **kw):
        with self.collector() as conn:
            return run_identity_cycle(conn, get_once=web, pause=lambda _: None, host_pause_s=0, **kw)

    def row(self, key):
        with self.owner() as conn:
            return conn.execute("SELECT * FROM jobwatch.research_discovered_boards WHERE board_key=%s", (key,)).fetchone()

    def attempts(self, key=None):
        with self.owner() as conn:
            if key:
                return conn.execute("SELECT * FROM jobwatch.identity_attempts WHERE board_key=%s ORDER BY id", (key,)).fetchall()
            return conn.execute("SELECT * FROM jobwatch.identity_attempts ORDER BY id").fetchall()

    # ------------------------------------------------------------------ watchlist-only discovery

    def test_watchlist_page_creates_board_and_anchors_identity_without_directories(self):
        emp = self.make_employer("healf", "https://healf.com/pages/careers")
        web = FakeWeb({"https://healf.com/pages/careers": (200, "<iframe src='https://jobs.ashbyhq.com/healf/embed'></iframe>")})
        s = self.cycle(web, now=NOW)
        self.assertEqual((s["watchlist_boards_created"], s["boards_verified"]), (1, 1))
        row = self.row("ashby:healf")
        self.assertEqual(row["directory_sources"], ["watchlist:healf"])
        self.assertEqual((row["identity_status"], row["identity_tier"], row["employer_id"]),
                         ("verified_owner_anchor", "owner_anchor", emp))
        self.assertEqual(row["careers_url"], "https://healf.com/pages/careers")
        self.assertEqual(row["probe_status"], "unprobed")  # still needs probing; identity is not vacancy evidence
        with self.owner() as conn:
            flagged = conn.execute("SELECT investigation_requested_by FROM jobwatch.discovered_boards "
                                   "WHERE board_key='ashby:healf'").fetchone()
        self.assertEqual(flagged["investigation_requested_by"], "identity:watchlist_scan")
        methods = [(a["method"], a["outcome"]) for a in self.attempts()]
        self.assertEqual(methods, [("watchlist_scan", "scanned"), ("owner_anchor", "verified")])
        self.assertEqual(self.attempts("ashby:healf")[0]["evidence"]["page_url"], "https://healf.com/pages/careers")
        self.assertEqual(web.calls, ["https://healf.com/pages/careers"])  # one fetch served discovery and identity

    def test_name_matched_unprobed_watchlist_boards_are_flagged_for_probing_only(self):
        self.make_employer("redgate", "https://www.red-gate.com/careers")
        self.board("ashby", "redgate", probe_status="unprobed", priority_vacancies=0, review_vacancies=0)
        web = FakeWeb({"https://www.red-gate.com/careers": (200, "<div id=app></div>")})
        s = self.cycle(web, now=NOW)
        self.assertEqual(s["watchlist_hint_boards_flagged"], 1)
        with self.owner() as conn:
            row = conn.execute("SELECT investigation_requested_by, identity_status, identity_tier FROM jobwatch.discovered_boards "
                               "WHERE board_key='ashby:redgate'").fetchone()
        self.assertEqual(dict(row), {"investigation_requested_by": "identity:watchlist_hint",
                                     "identity_status": "not_checked", "identity_tier": "none"})

    def test_recorded_ats_url_creates_registry_entry_but_needs_independent_provenance(self):
        self.make_employer("fifty-one-degrees-51d", "https://jobs.ashbyhq.com/51d", "Fifty One Degrees (51D)")
        web = FakeWeb({"https://jobs.ashbyhq.com/51d": (200, '<script>{"publicWebsite":"https://www.51d.co/"}</script>'),
                       "https://www.51d.co/": (200, "<a href='/careers'>Careers</a>"),
                       "https://www.51d.co/careers": (200, "<a href='https://jobs.ashbyhq.com/51d'>Open roles</a>")})
        s = self.cycle(web, now=NOW)
        self.assertEqual(s["watchlist_boards_created"], 1)
        rows = [(a["method"], a["outcome"], a["reason_code"]) for a in self.attempts("ashby:51d")]
        self.assertEqual(rows[0], ("owner_anchor", "not_corroborated", "owner_url_is_board_needs_independent_provenance"))
        self.assertEqual(rows[1][:2], ("ats_declared_crawl", "verified"))
        row = self.row("ashby:51d")
        self.assertEqual(row["identity_tier"], "bidirectional")
        self.assertEqual(row["employer_id"], self.scalar("SELECT id FROM jobwatch.employers WHERE slug='fifty-one-degrees-51d'"))

    # ------------------------------------------------------------------ ambiguity and owner review

    def test_two_employers_claiming_one_board_escalates_and_owner_review_decides(self):
        self.make_employer("relay-technologies", "https://www.relaytech.co/careers", "Relay Technologies")
        self.make_employer("relay-logistics", "https://relay.example/careers", "Relay Logistics")
        key = self.board("ashby", "relay", company_hint="Relay")
        ref = "<a href='https://jobs.ashbyhq.com/relay'>Jobs</a>"
        web = FakeWeb({"https://www.relaytech.co/careers": (200, ref), "https://relay.example/careers": (200, ref)})
        s = self.cycle(web, now=NOW)
        self.assertEqual(s["reviews_opened"], 1)
        row = self.row(key)
        self.assertEqual((row["identity_status"], row["identity_review_open"]), ("escalated", True))
        self.assertIsNone(row["employer_id"])
        with self.owner() as conn:
            report = stage_auto_candidates(conn, policy=AutoActivationPolicy(), dry_run=True)
        deferred = {d["board_key"]: d["reasons"] for d in report["deferred"]}
        self.assertIn("identity_review_open", deferred[key])
        self.assertIn("identity_escalated", deferred[key])

        review = self.scalar("SELECT id FROM jobwatch.identity_reviews WHERE board_key=%s", (key,))
        values = {"actor": "owner:test", "decision_id": str(uuid4()), "review_id": str(review), "board_key": key,
                  "expected_attempt_id": "999999", "decision": "confirm", "checked_at": NOW.isoformat(),
                  "evidence_url": "https://www.relaytech.co/careers", "wording": "Relay Technologies careers page links its Ashby board"}
        with self.owner() as conn:
            with self.assertRaises(OwnerError), conn.transaction():
                actor(conn, "owner:test")
                execute_recipe(conn, "decide_board_identity", values)  # stale attempt id is refused
            values["expected_attempt_id"] = str(row["identity_last_attempt_id"])
            with conn.transaction():
                actor(conn, "owner:test")
                execute_recipe(conn, "decide_board_identity", values)
        row = self.row(key)
        self.assertEqual((row["identity_owner_decision"], row["identity_review_open"]), ("confirm", False))
        with self.owner() as conn:
            report = stage_auto_candidates(conn, policy=AutoActivationPolicy(), dry_run=True)
        self.assertIn(key, report["eligible"])
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.owner_audit WHERE table_name='identity_review_decisions'"), 1)

    def test_backlink_from_mismatched_domain_never_activates(self):
        key = self.board("greenhouse", "platformsh", company_hint="platformsh")
        web = FakeWeb({"https://job-boards.greenhouse.io/platformsh": (200, "<a class='logo' href='https://developer.upsun.com/'>x</a>"),
                       "https://developer.upsun.com/": (200, "<a href='https://job-boards.greenhouse.io/platformsh'>Jobs</a>")})
        self.cycle(web, now=NOW, include_scans=False)
        row = self.row(key)
        self.assertEqual((row["identity_status"], row["identity_tier"], row["identity_reason"]),
                         ("escalated", "ats_declared", "domain_name_mismatch"))
        with self.owner() as conn:
            report = stage_auto_candidates(conn, policy=AutoActivationPolicy(), dry_run=True)
        self.assertNotIn(key, report["eligible"])

    # ------------------------------------------------------------------ employer resolution

    def test_domain_based_employer_resolution_and_slug_conflicts(self):
        acme = self.make_employer("acme", "https://www.acme.example/careers")
        self.make_employer("globex", "https://globex.com/jobs")
        k1 = self.board("greenhouse", "acmejobs", company_hint="Acme Jobs")
        k2 = self.board("greenhouse", "globex", company_hint="Globex")
        web = FakeWeb({
            "https://job-boards.greenhouse.io/acmejobs": (302, "", {"Location": "https://www.acme.example/careers"}),
            "https://www.acme.example/careers": (200, "<script src='https://boards.greenhouse.io/embed/job_board/js?for=acmejobs'></script>"),
            "https://job-boards.greenhouse.io/globex": (302, "", {"Location": "https://careers.globex.io/"}),
            "https://careers.globex.io/": (200, "<a href='https://job-boards.greenhouse.io/globex'>Jobs</a>"),
        })
        self.cycle(web, now=NOW, include_scans=False)
        r1, r2 = self.row(k1), self.row(k2)
        self.assertEqual((r1["identity_status"], r1["employer_id"], r1["identity_domain"]), ("verified_official_link", acme, "acme.example"))
        self.assertEqual((r2["identity_status"], r2["identity_reason"]), ("escalated", "employer_slug_domain_conflict"))
        conflicts = self.attempts(k2)[-1]["conflicts"]
        self.assertEqual(conflicts[-1]["kind"], "employer_slug_domain_conflict")
        self.assertEqual(self.attempts(k2)[-1]["evidence"]["page_url"], "https://careers.globex.io/")  # conflicting evidence kept

    def test_staging_reuses_the_domain_employer_and_activation_marks_it_listed(self):
        acme = self.make_employer("acme", "https://www.acme.example/careers")
        key = self.board("greenhouse", "acmejobs", company_hint="Acme Jobs")
        web = FakeWeb({"https://job-boards.greenhouse.io/acmejobs": (302, "", {"Location": "https://www.acme.example/careers"}),
                       "https://www.acme.example/careers": (200, "<a href='https://job-boards.greenhouse.io/acmejobs'>x</a>")})
        self.cycle(web, now=NOW, include_scans=False)
        with self.owner() as conn:
            report = stage_auto_candidates(conn, policy=AutoActivationPolicy(), dry_run=False)
        self.assertEqual([s["board_key"] for s in report["staged"]], [key])
        sid = report["staged"][0]["source_id"]
        self.assertEqual(self.scalar("SELECT employer_id FROM jobwatch.sources WHERE id=%s", (sid,)), acme)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.employers"), 2)  # 'test' fixture + acme; no duplicate

    # ------------------------------------------------------------------ retries, cooldowns, history

    def test_retry_schedule_is_persisted_and_respected(self):
        key = self.board("ashby", "modal", official_website="https://modal.com/")
        web = FakeWeb({"https://modal.com/": (200, "<a href='/careers'>Careers</a>"), "https://modal.com/careers": (200, "<div id=app></div>")})
        self.cycle(web, now=NOW, include_scans=False)
        row = self.row(key)
        self.assertEqual((row["identity_status"], row["identity_failure_streak"], row["identity_attempt_count"]),
                         ("hosted_link_only", 1, 1))
        self.assertEqual(row["identity_next_attempt_at"], NOW + timedelta(days=14))
        s = self.cycle(web, now=NOW + timedelta(days=1), include_scans=False)
        self.assertEqual(s["attempts"], 0)
        self.cycle(web, now=NOW + timedelta(days=15), include_scans=False)
        row = self.row(key)
        self.assertEqual((row["identity_failure_streak"], row["identity_attempt_count"]), (2, 2))
        self.assertEqual(len(self.attempts(key)), 2)

    def test_429_persists_a_host_cooldown_across_runs(self):
        key = self.board("ashby", "busy", official_website="https://busy.example/")
        web = FakeWeb({"https://busy.example/": (429, "", {"Retry-After": "600"})})
        s = self.cycle(web, now=NOW, include_scans=False)
        self.assertEqual(s["cooldowns_set"], 1)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.identity_host_cooldowns WHERE host='busy.example'"), 1)
        self.assertEqual(self.row(key)["identity_failure_streak"], 0)
        calls = len(web.calls)
        with self.collector() as conn, conn.transaction():
            conn.execute("UPDATE jobwatch.discovered_boards SET identity_next_attempt_at=NULL, identity_verifier_version='' "
                         "WHERE board_key=%s", (key,))
        s = self.cycle(web, include_scans=False)
        self.assertEqual(len(web.calls), calls)  # the cooling-down host is not contacted
        self.assertEqual(s["outcomes"], {"rate_limited": 1})

    def test_history_is_append_only(self):
        key = self.board("ashby", "modal", official_website="https://modal.com/")
        self.cycle(FakeWeb({}), now=NOW, include_scans=False)
        for user in ("jobwatch_collector", "jobwatch_owner"):
            with self.target.connect(user) as conn:
                with self.assertRaises(psycopg.Error):
                    conn.execute("UPDATE jobwatch.identity_attempts SET outcome='verified' WHERE board_key=%s", (key,))
        with self.target.connect() as conn:  # even the schema owner is stopped by the trigger
            with self.assertRaises(psycopg.errors.RaiseException):
                conn.execute("DELETE FROM jobwatch.identity_attempts")

    def test_shadow_mode_writes_nothing_and_failures_leave_sources_alone(self):
        self.make_employer("wise", "https://wise.jobs/")
        key = self.board("lever", "kpler", company_hint="Kpler")
        before = {t: self.scalar(f"SELECT count(*) FROM jobwatch.{t}") for t in
                  ("identity_attempts", "discovered_boards", "identity_reviews", "sources", "postings", "employers")}
        src_before = self.scalar("SELECT json_agg(s ORDER BY id)::text FROM jobwatch.sources s")
        web = FakeWeb({"https://wise.jobs/": (200, "<a href='https://boards.greenhouse.io/embed/job_board?for=wise'>x</a>"),
                       "https://jobs.lever.co/kpler": (503, "")})
        s = self.cycle(web, now=NOW, dry_run=True)
        self.assertTrue(s["dry_run"])
        self.assertEqual(s["watchlist_boards_created"], 1)
        self.assertEqual({r["kind"] for r in s["results"]}, {"watchlist_scan", "board"})
        after = {t: self.scalar(f"SELECT count(*) FROM jobwatch.{t}") for t in before}
        self.assertEqual(before, after)
        self.assertEqual(self.row(key)["identity_status"], "not_checked")
        self.cycle(web, now=NOW, include_scans=False)  # a real failing run
        self.assertEqual(self.row(key)["identity_reason"], "hosted_board_unreachable")
        self.assertEqual(self.scalar("SELECT json_agg(s ORDER BY id)::text FROM jobwatch.sources s"), src_before)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.sources WHERE status='paused'"), 0)

    def test_no_transaction_is_held_open_during_network_io(self):
        from psycopg.pq import TransactionStatus
        self.make_employer("wise", "https://wise.jobs/")
        self.board("ashby", "modal", official_website="https://modal.com/")
        pages = {"https://wise.jobs/": (200, "<a href='https://boards.greenhouse.io/embed/job_board?for=wise'>x</a>"),
                 "https://modal.com/": (200, "<a href='/careers'>c</a>"), "https://modal.com/careers": (200, "x")}
        for dry_run in (True, False):
            with self.collector() as conn:
                inner = FakeWeb(pages)
                states = []

                def web(url, **kw):
                    states.append(conn.info.transaction_status)
                    return inner(url, **kw)
                run_identity_cycle(conn, get_once=web, pause=lambda _: None, host_pause_s=0, now=NOW, dry_run=dry_run)
                self.assertTrue(states)
                self.assertEqual(set(states), {TransactionStatus.IDLE}, dry_run)
                if dry_run:  # the session is restored for any later use of the connection
                    self.assertEqual(conn.execute("SHOW default_transaction_read_only").fetchone()["default_transaction_read_only"], "off")

    def test_budget_exhaustion_is_reported_and_unfinished_boards_stay_due(self):
        for i in range(3):
            self.board("ashby", f"co{i}", official_website=f"https://co{i}.example/")
        web = FakeWeb({f"https://co{i}.example/": (200, "<p>x</p>") for i in range(3)})
        s = self.cycle(web, now=NOW, include_scans=False, max_requests=2)
        self.assertEqual(s["budget_exhausted"], "max_requests")
        self.assertEqual(s["queue_remaining"]["boards"], 1)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.identity_attempts"), 2)
