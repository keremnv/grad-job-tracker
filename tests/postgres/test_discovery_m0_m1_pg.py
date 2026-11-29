"""Disposable PostgreSQL 17 tests for M0 discovery hardening and M1 Workday collection (migration 0015)."""
import json
from uuid import uuid4

import psycopg

from jobwatch.discovery.directory_discovery import DirectoryBoard, DiscoveryRateLimitError
from jobwatch.feeds import HTTPStatusError
from jobwatch.postgres.auto_activation import (
    AUTO_DISCOVERY_PREFIX,
    AutoActivationPolicy,
    deactivation_report,
    stage_auto_candidates,
    validate_staged_candidates,
)
from jobwatch.postgres.directory_discovery import run_discovery_cycle, sync_directory_boards
from jobwatch.postgres.endpoints import activate_source, check_endpoint
from jobwatch.postgres.publisher import Collector
from support import DatabaseTest, actor

NS = 'http://www.sitemaps.org/schemas/sitemap/0.9'
UK_GRAD_JOB = {"id": 11, "internal_job_id": 1, "title": "Graduate Software Engineer 2027",
               "absolute_url": "https://job-boards.greenhouse.io/gh1/jobs/11",
               "location": {"name": "London, United Kingdom"}, "content": "2027 graduate Python role in London."}


def gh_payload(jobs):
    return json.dumps({"jobs": jobs, "meta": {"total": len(jobs)}}).encode()


class DiscoveryHardeningPgTests(DatabaseTest):
    def _sync(self, conn, boards):
        sync_directory_boards(
            conn,
            [DirectoryBoard(p, b, b.title(), False, "ats-scrapers:test", "https://example.org/dir.csv") for p, b in boards],
            directory_source="ats-scrapers:test",
            provenance={"sha256": "a" * 64},
        )

    def _cycle(self, conn, get_bytes, pauses=None, **kwargs):
        return run_discovery_cycle(
            conn, refresh_directories=False, providers=("greenhouse", "ashby", "lever"),
            max_boards=10, max_requests=50, delay_s=0, verify_identity_limit=5,
            get_bytes=get_bytes, pause=(pauses.append if pauses is not None else (lambda _: None)), **kwargs,
        )

    def test_rate_limits_are_scoped_to_the_limiting_host(self):
        def fake(url, **kwargs):
            if "api.lever.co" in url:
                return 429, b"", url
            if "boards-api.greenhouse.io/v1/boards/gh1" in url:
                return 200, gh_payload([UK_GRAD_JOB]), url
            if "boards-api.greenhouse.io" in url:
                return 200, gh_payload([]), url
            if "api.ashbyhq.com" in url:
                return 200, json.dumps({"jobs": []}).encode(), url
            if "greenhouse.io/gh1" in url:  # hosted page during identity verification
                return 429, b"", url
            raise AssertionError(url)

        with self.target.connect("jobwatch_collector") as conn:
            self._sync(conn, [("greenhouse", "gh1"), ("greenhouse", "gh2"), ("ashby", "as1"), ("lever", "lv1"), ("lever", "lv2")])
            summary = self._cycle(conn, fake)
            self.assertIsNone(summary["halted_reason"])
            self.assertEqual(summary["rate_limited_providers"], {"lever": 2})
            self.assertEqual(summary["identity_rate_limited"], 1)
            rows = {r["board_key"]: r for r in conn.execute(
                "SELECT board_key, probe_status, identity_status, last_probed_at FROM jobwatch.discovered_boards")}
            self.assertEqual(rows["greenhouse:gh1"]["probe_status"], "active_uk_relevant")
            self.assertEqual(rows["greenhouse:gh1"]["identity_status"], "not_checked")  # retried by a later run
            self.assertIsNotNone(rows["ashby:as1"]["last_probed_at"])
            self.assertIsNotNone(rows["greenhouse:gh2"]["last_probed_at"])
            # A rate-limited board is not blamed: no probe state, status or backoff is written.
            self.assertIsNone(rows["lever:lv1"]["last_probed_at"])
            self.assertEqual(rows["lever:lv1"]["probe_status"], "unprobed")

    def test_short_retry_after_is_honoured_once_and_all_limited_providers_halt(self):
        calls = {"n": 0}

        def flaky(url, **kwargs):
            if "api.lever.co" in url:
                calls["n"] += 1
                if calls["n"] == 1:
                    raise DiscoveryRateLimitError("HTTP 429", host="api.lever.co", retry_after=5)
                return 200, b"[]", url
            raise AssertionError(url)

        pauses = []
        with self.target.connect("jobwatch_collector") as conn:
            self._sync(conn, [("lever", "lv1")])
            summary = self._cycle(conn, flaky, pauses)
            self.assertEqual(summary["retry_after_waits"], 1)
            self.assertIn(5, pauses)
            self.assertEqual(summary["rate_limited_providers"], {})
            self.assertEqual(conn.execute("SELECT probe_status FROM jobwatch.discovered_boards WHERE board_key='lever:lv1'").fetchone()["probe_status"], "empty")

            self._sync(conn, [("ashby", "as9")])

            def limited(url, **kwargs):
                raise DiscoveryRateLimitError("HTTP 429", host="api.ashbyhq.com", retry_after=3600)
            summary = run_discovery_cycle(conn, refresh_directories=False, providers=("ashby",), max_boards=5, delay_s=0,
                                          get_bytes=limited, pause=lambda _: None)
            self.assertEqual(summary["halted_reason"], "rate_limited_429")
            self.assertEqual(summary["retry_after_waits"], 0)  # 3600s exceeds the bounded wait

    def test_lever_page_cap_is_persisted(self):
        jobs = [{"id": f"id-{i}", "text": f"Role {i}", "categories": {"location": "Berlin"},
                 "hostedUrl": f"https://jobs.lever.co/big/id-{i}"} for i in range(100)]
        with self.target.connect("jobwatch_collector") as conn:
            self._sync(conn, [("lever", "big")])
            summary = self._cycle(conn, lambda url, **kw: (200, json.dumps(jobs).encode(), url))
            self.assertEqual(summary["truncated_pages"], 1)
            row = conn.execute("SELECT probe_truncated, total_vacancies FROM jobwatch.research_discovered_boards "
                               "WHERE board_key='lever:big'").fetchone()
            self.assertTrue(row["probe_truncated"])
            self.assertEqual(row["total_vacancies"], 100)


class ActivationHardeningPgTests(DatabaseTest):
    def _seed_board(self, conn, board, *, id_status="verified_official_link"):
        sync_directory_boards(conn, [DirectoryBoard("greenhouse", board, board.title(), True, "ats-scrapers:test",
                                                    "https://example.org/dir.csv")],
                              directory_source="ats-scrapers:test", provenance={"sha256": "a" * 64})
        conn.execute(
            "UPDATE jobwatch.discovered_boards SET probe_status='active_uk_relevant', http_status=200, total_vacancies=5, "
            "uk_vacancies=1, priority_vacancies=1, identity_status=%s, identity_checked_at=now(), "
            "careers_url='https://example.co.uk/careers', official_website='https://example.co.uk', "
            "identity_evidence='Official site links board', last_probed_at=now() WHERE board_key=%s",
            (id_status, f"greenhouse:{board}"))

    def _auto_candidate(self, board, failed_validations):
        with self.target.connect("jobwatch_owner") as owner, owner.transaction():
            actor(owner)
            sid = owner.execute(
                "INSERT INTO jobwatch.sources(provider,board,region,employer_id,status,validation_url,mapping_verified_at,"
                "mapping_verified_by,mapping_evidence,discovered_by) VALUES ('lever',%s,'global',%s,'candidate',"
                "'https://example.org/careers',now(),'policy','ev',%s) RETURNING id",
                (board, self.employer, AUTO_DISCOVERY_PREFIX + "test")).fetchone()["id"]
        with self.target.connect("jobwatch_collector") as col, col.transaction():
            col.execute("SELECT set_config('jobwatch.actor', 'collector:test', true)")
            for _ in range(failed_validations):
                rid = uuid4()
                col.execute("INSERT INTO jobwatch.collection_runs(id,source_id,mode,request_version,processing_revision) "
                            "VALUES (%s,%s,'validate','lever:offset100-v1','pipeline-v1')", (rid, sid))
                col.execute("UPDATE jobwatch.collection_runs SET status='failed',finished_at=now(),error='endpoint_validation_failed' "
                            "WHERE id=%s", (rid,))
        return sid

    def test_failed_candidates_never_block_staging_retries_are_bounded_and_decisions_persist(self):
        for i in range(3):
            self._auto_candidate(f"exhausted{i}", failed_validations=3)
        retry_sid = self._auto_candidate("retryme", failed_validations=1)
        with self.target.connect("jobwatch_collector") as conn:
            self._seed_board(conn, "gooduk")
            self._seed_board(conn, "unverifieduk", id_status="hosted_link_only")
        policy = AutoActivationPolicy(max_activations_per_run=3)

        with self.target.connect("jobwatch_owner") as owner:
            dry = stage_auto_candidates(owner, policy=policy, dry_run=True)
            self.assertEqual(dry["eligible"], ["greenhouse:gooduk"])
            self.assertEqual(owner.execute("SELECT count(*) AS n FROM jobwatch.discovered_boards "
                                           "WHERE activation_checked_at IS NOT NULL").fetchone()["n"], 0)  # dry run writes nothing

            live = stage_auto_candidates(owner, policy=policy, dry_run=False)
            # Before M0, three exhausted candidates consumed the whole per-run cap forever.
            self.assertEqual([s["board_key"] for s in live["staged"]], ["greenhouse:gooduk"])
            self.assertEqual(live["candidate_states"], {"pending": 0, "retryable": 1, "exhausted": 3})
            self.assertEqual(sorted(live["validation_exhausted"]), ["lever:exhausted0", "lever:exhausted1", "lever:exhausted2"])
            self.assertEqual(live["deferral_reasons"]["identity_not_verified_official"], 1)
            self.assertEqual(live["capacity"]["max_monitored_boards"], 60)
            rows = {r["board_key"]: r for r in owner.execute(
                "SELECT board_key, activation_checked_at, activation_reasons FROM jobwatch.research_discovered_boards")}
            self.assertEqual(rows["greenhouse:gooduk"]["activation_reasons"], [])
            self.assertIsNotNone(rows["greenhouse:gooduk"]["activation_checked_at"])
            self.assertIn("identity_not_verified_official", rows["greenhouse:unverifieduk"]["activation_reasons"])

        checked = []

        def fake_endpoint(url):
            checked.append(url)
            if "greenhouse" in url:
                return {"jobs": [{"id": 101, "internal_job_id": 1, "title": "Graduate Engineer",
                                  "absolute_url": "https://job-boards.greenhouse.io/gooduk/jobs/101",
                                  "location": {"name": "London"}, "content": "Role"}], "meta": {"total": 1}}
            return []

        collector = Collector(self.target.config("jobwatch_collector"), actor="collector:test")
        report = validate_staged_candidates(collector, policy=policy, get_json=fake_endpoint, pause=lambda _: None)
        self.assertEqual(report["skipped_exhausted"], 3)
        self.assertEqual(report["checked"], 2)  # the new candidate and the bounded retry, never the exhausted ones
        self.assertFalse(any("exhausted" in u for u in checked))
        self.assertTrue(any(f"/postings/retryme" in u for u in checked))
        self.assertIsNotNone(retry_sid)

    def test_deactivation_report_runs_in_a_read_only_session(self):
        with self.target.connect("jobwatch_owner") as owner:
            result = deactivation_report(owner)
            self.assertTrue(result["dry_run"])
            self.assertEqual(result["paused"], [])
            with self.assertRaises(psycopg.errors.ReadOnlySqlTransaction):
                with owner.transaction():
                    owner.execute("UPDATE jobwatch.sources SET status=status")


def sitemap(*locs):
    return f'<?xml version="1.0"?><urlset xmlns="{NS}">' + ''.join(f'<url><loc>{u}</loc></url>' for u in locs) + '</urlset>'


def page(title, req, valid='2026-12-14'):
    ld = {'@context': 'http://schema.org', '@type': 'JobPosting', 'title': title, 'description': f'{title} description.',
          'identifier': {'@type': 'PropertyValue', 'value': req}, 'datePosted': '2026-11-20', 'validThrough': valid,
          'employmentType': 'FULL_TIME',
          'jobLocation': {'@type': 'Place', 'address': {'addressLocality': 'Bristol', 'addressCountry': 'United Kingdom'}}}
    return f'<html><script type="application/ld+json">{json.dumps(ld)}</script></html>'


class WorkdayCollectionPgTests(DatabaseTest):
    GRAD = 'https://acme.wd3.myworkdayjobs.com/Graduate_careers'
    MAIN = 'https://acme.wd3.myworkdayjobs.com/Acme_Careers'

    def _register(self, board):
        with self.target.connect("jobwatch_owner") as owner, owner.transaction():
            actor(owner)
            return owner.execute(
                "INSERT INTO jobwatch.sources(provider,board,region,employer_id,status,validation_url,mapping_verified_at,"
                "mapping_verified_by,mapping_evidence,discovered_by) VALUES ('workday',%s,'global',%s,'candidate',"
                "'https://www.acme.example/careers',now(),'owner','Official careers page links the tenant career site','owner')"
                " RETURNING id", (board, self.employer)).fetchone()["id"]

    def _validate_and_activate(self, collector, sid, pages):
        check = check_endpoint(collector, sid, get_text=self._fake(pages), pause=lambda _: None)
        self.assertEqual(check["status"], "validated")
        self.assertFalse(check["absence_safe"])
        with self.target.connect("jobwatch_owner") as owner:
            activate_source(owner, sid, check["run_id"], actor="owner:test")
        return check

    @staticmethod
    def _fake(pages):
        def get(url, **kwargs):
            value = pages[url]
            if isinstance(value, Exception):
                raise value
            return value
        return get

    def test_schema_admits_only_wellformed_global_workday_sources(self):
        for board, region in (('acme.wd3.Site', 'eu'), ('not-a-workday-board', 'global'), ('Acme.wd3.Site', 'global')):
            with self.assertRaises(psycopg.errors.CheckViolation):
                with self.target.connect("jobwatch_owner") as owner, owner.transaction():
                    actor(owner)
                    owner.execute("INSERT INTO jobwatch.sources(provider,board,region,employer_id) VALUES ('workday',%s,%s,%s)",
                                  (board, region, self.employer))

    def test_positive_only_collection_coverage_and_cross_site_listings(self):
        grad_jobs = [self.GRAD + '/job/Bristol/Data-Science-Graduate_163351-1', self.GRAD + '/job/Leeds/Cyber-Graduate_163311-1']
        main_job = self.MAIN + '/job/Bristol/Data-Science-Graduate_163351-1'  # same requisition, other career site
        pages = {
            self.GRAD + '/siteMap.xml': sitemap(*grad_jobs),
            grad_jobs[0]: page('Data Science Graduate Scheme', '163351'),
            grad_jobs[1]: page('Cyber Security Graduate Scheme', '163311'),
            self.MAIN + '/siteMap.xml': sitemap(main_job),
            main_job: page('Data Science Graduate Scheme', '163351'),
        }
        collector = Collector(self.target.config("jobwatch_collector"), actor="collector:test")
        grad = self._register('acme.wd3.Graduate_careers')
        main = self._register('acme.wd3.Acme_Careers')
        check = self._validate_and_activate(collector, grad, pages)
        self._validate_and_activate(collector, main, pages)

        with self.target.connect("jobwatch_collector") as conn:
            val = conn.execute("SELECT coverage, absence_safe FROM jobwatch.collection_runs WHERE id=%s", (check["run_id"],)).fetchone()
            self.assertEqual(val["coverage"]["enumeration"]["status"], "below_known_cap_unverified")
            self.assertFalse(val["absence_safe"])

        rid, outcome = collector.collect_source(grad, get_text=self._fake(pages), pause=lambda _: None)
        self.assertEqual(outcome, "published")
        collector.collect_source(main, get_text=self._fake(pages), pause=lambda _: None)

        with self.target.connect("jobwatch_owner") as conn:
            run = conn.execute("SELECT absence_safe, coverage, source_records, vacancies FROM jobwatch.collection_runs WHERE id=%s",
                               (rid,)).fetchone()
            self.assertFalse(run["absence_safe"])
            self.assertEqual(run["vacancies"], 2)
            self.assertEqual(run["coverage"]["vacancy_evidence"]["complete"], 2)
            self.assertEqual(run["coverage"]["absence"]["basis"], "sitemap_absence_is_not_closure")
            row = conn.execute("SELECT p.status, v.source_dates, v.extra_fields, v.deadlines FROM jobwatch.postings p "
                               "JOIN jobwatch.posting_versions v ON v.id=p.current_version_id "
                               "WHERE p.posting_key='workday:acme.wd3.graduate_careers:163351-1'").fetchone()
            self.assertEqual(row["status"], "listed")
            self.assertEqual(row["source_dates"]["validThrough"], "2026-12-14")
            self.assertEqual(row["extra_fields"]["workday"]["cross_site_key"], "workday:acme:163351")
            self.assertFalse(any(d.get("source_field") == "application_deadline" for d in row["deadlines"]))
            cross = conn.execute("SELECT listings, posting_keys FROM jobwatch.posting_cross_listings "
                                 "WHERE cross_site_key='workday:acme:163351'").fetchone()
            self.assertEqual(cross["listings"], 2)
            self.assertEqual(len(set(cross["posting_keys"])), 2)  # never merged at ingestion

        # A vacancy that drops out of the sitemap is not inferred closed.
        pages[self.GRAD + '/siteMap.xml'] = sitemap(grad_jobs[1])
        _, outcome = collector.collect_source(grad, get_text=self._fake(pages), pause=lambda _: None)
        self.assertEqual(outcome, "published")
        with self.target.connect("jobwatch_owner") as conn:
            status = conn.execute("SELECT status, missing_since FROM jobwatch.postings "
                                  "WHERE posting_key='workday:acme.wd3.graduate_careers:163351-1'").fetchone()
            self.assertEqual(status["status"], "listed")
            self.assertIsNone(status["missing_since"])

        # A blocked site fails the run without publishing or changing any posting.
        pages[self.GRAD + '/siteMap.xml'] = HTTPStatusError(403)
        with self.assertRaises(Exception):
            collector.collect_source(grad, get_text=self._fake(pages), pause=lambda _: None)
        with self.target.connect("jobwatch_owner") as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM jobwatch.postings WHERE provider='workday' "
                                          "AND status='listed'").fetchone()["n"], 3)

    def test_workday_is_never_auto_activatable(self):
        from jobwatch.postgres.auto_activation import evaluate_board_eligibility
        ok, reasons = evaluate_board_eligibility(
            {"provider": "workday", "board": "acme.wd3.Site", "region": "global", "probe_status": "active_uk_relevant",
             "priority_vacancies": 1, "identity_status": "verified_official_link", "careers_url": "https://acme.example",
             "identity_evidence": "x", "total_vacancies": 3}, fleet_monitored=0, fleet_listed_postings=0)
        self.assertFalse(ok)
        self.assertIn("unsupported_provider", reasons)
