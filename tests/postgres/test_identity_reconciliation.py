"""Board identity, registration reviews and activation as one workflow. Disposable PostgreSQL 17, synthetic records, no network."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import threading
from unittest.mock import patch

from support import DatabaseTest, actor
from jobwatch.discovery.directory_discovery import DirectoryBoard, IdentityCheckResult, probe_ats_board, verify_board_identity
from jobwatch.discovery.employer_seeds import candidate_from_row
from jobwatch.discovery.focused import Crawler
from jobwatch.postgres import auto_activation, endpoints
from jobwatch.postgres.auto_activation import (AUTO_DISCOVERY_PREFIX, activate_validated_candidates, deactivate_auto_source,
    deactivation_report, reactivate_auto_source, stage_auto_candidates, validate_staged_candidates)
from jobwatch.postgres.directory_discovery import record_board_probe, sync_directory_boards
from jobwatch.postgres.employer_registration import register_candidate, review_registration
from jobwatch.postgres.endpoints import SourceCheckError, activate_source, check_endpoint
from jobwatch.postgres.focused_discovery import Store, candidate_sources, discovery_plan, record_board_evidence, register_crawl_candidate
from jobwatch.postgres.publisher import Collector
from jobwatch.postgres.source_registration import resolve_board_employer, route_registration, save_identity, stage_verified_board
from test_focused_discovery import Scorer, Transport, response

AT = datetime(2026, 12, 20, tzinfo=timezone.utc)
ACTOR = 'fixture:identity'
ASHBY = 'https://jobs.ashbyhq.com/'
SITE = 'https://www.example.org/'


def ashby_feed(board):
    return lambda _url: {'apiVersion': '1', 'jobs': [{'id': 'a1', 'title': 'Graduate Engineer', 'location': 'London', 'isListed': True, 'descriptionHtml': 'Python',
                                  'jobUrl': f'{ASHBY}{board}/a1', 'applyUrl': f'{ASHBY}{board}/a1/application'}]}


class Workflow(DatabaseTest):
    def owner(self):
        return self.target.connect('jobwatch_owner')

    def collector(self):
        return self.target.connect('jobwatch_collector')

    def employer_row(self, slug, name, careers_url):
        with self.owner() as conn, conn.transaction():
            actor(conn)
            return conn.execute('INSERT INTO jobwatch.employers(slug,name,careers_url) VALUES (%s,%s,%s) RETURNING id',
                                (slug, name, careers_url)).fetchone()['id']

    def set_site(self, url, name='Example Group'):
        with self.owner() as conn, conn.transaction():
            actor(conn)
            conn.execute('UPDATE jobwatch.employers SET careers_url=%s,name=%s WHERE id=%s', (url, name, self.employer))

    def register(self, board='acme', name='Test', website=SITE):
        row = candidate_from_row('ats_companies', {'name': name, 'ats': 'ashby', 'slug': board, 'url': ASHBY + board},
                                 source_uri='https://list.example/', snapshot_sha256='0' * 64, row_locator=board, observed_at=AT)
        with self.collector() as conn:
            rid = register_candidate(conn, row, actor=ACTOR)[0]
            self.assertEqual(route_registration(conn, rid)['status'], 'routed')
        return rid

    def review(self, rid, status, expected, employer=None):
        with self.owner() as conn:
            return review_registration(conn, rid, employer_id=(employer or self.employer) if status == 'accepted' else None, status=status,
                                       reason='Synthetic', actor='fixture:owner', expected_review_id=expected)

    def directory_board(self, board='acme', company='Acme', provider='ashby', **columns):
        columns = {'probe_status': 'active_uk_relevant', 'priority_vacancies': 1, 'uk_vacancies': 1, 'total_vacancies': 1, **columns}
        with self.collector() as conn:
            sync_directory_boards(conn, [DirectoryBoard(provider, board, company, True, 'ats-scrapers:test', 'https://list.example/x.csv')],
                                  directory_source='ats-scrapers:test', provenance={'sha256': 'a' * 64})
            conn.execute('UPDATE jobwatch.discovered_boards SET ' + ','.join(k + '=%s' for k in columns) + ' WHERE board_key=%s',
                         (*columns.values(), f'{provider}:{board.lower()}'))
        return f'{provider}:{board.lower()}'

    def verified(self, website=SITE, careers=SITE + 'careers', at=None):
        return dict(identity_status='verified_official_link', identity_checked_at=at or AT, identity_evidence='Synthetic two-way link',
                    official_website=website, careers_url=careers)

    def board(self, key='ashby:acme'):
        with self.owner() as conn:
            return conn.execute('SELECT * FROM jobwatch.discovered_boards WHERE board_key=%s', (key,)).fetchone()

    def status(self, sid):
        return self.scalar('SELECT status FROM jobwatch.sources WHERE id=%s', (sid,))

    def staged(self, board='acme', company='Test'):
        """A reviewed board staged by the automatic policy and validated, one step before activation."""
        rid = self.register(board, company)
        self.directory_board(board, company, **self.verified())
        review = self.review(rid, 'accepted', None)
        self.set_site(SITE, company)
        with self.owner() as conn:
            report = stage_auto_candidates(conn, dry_run=False)
        self.assertEqual(len(report['staged']), 1, report)
        sid = report['staged'][0]['source_id']
        self.validate(sid, board)
        return rid, review, sid

    def validate(self, sid, board='acme'):
        # evidence_kind 'live' so that the real activation function runs; the transport is a fixture.
        check = check_endpoint(Collector(self.target.config('jobwatch_collector'), actor=ACTOR), sid, get_json=ashby_feed(board), pause=lambda _: None)
        self.assertEqual((check['status'], check['absence_safe']), ('validated', True))
        return check['run_id']

    def activate(self):
        with self.owner() as conn:
            return activate_validated_candidates(conn, dry_run=False)


class DisputeTests(Workflow):
    def test_crawl_to_refused_activation(self):
        """Crawl, registration, review, routing, identity, staging, validation, then a late dispute: nothing may monitor the source."""
        self.set_site(SITE)
        none = response(b'', status=404)
        transport = Transport({SITE + 'robots.txt': none, ASHBY + 'robots.txt': none,
            SITE: response(b'<a href="' + ASHBY.encode() + b'example-group">Jobs</a>'),
            ASHBY + 'example-group': response(b'{"publicWebsite":"https://example.org"}')})
        with self.collector() as conn:
            store = Store(conn, actor=ACTOR)
            run = Crawler(discovery_plan(conn, self.employer), store, transport, Scorer(), sleep=lambda _: None).run()
            self.assertEqual(run['two_way'], ['ashby:example-group'])
            outcome = next(c for c in candidate_sources(conn, store.rid) if c['board_address'])
            rid, _ = register_crawl_candidate(conn, outcome['discovery_outcome_id'], actor=ACTOR)
            self.assertEqual(route_registration(conn, rid), {'status': 'review_required'})
        with self.assertRaises(ValueError), self.owner() as conn:  # proof of identity is not a review
            stage_verified_board(conn, 'ashby:example-group', employer_id=self.employer, actor='owner:test')
        last = self.review(rid, 'accepted', None)
        with self.collector() as conn:
            self.assertEqual(route_registration(conn, rid)['status'], 'routed')
        with self.assertRaises(ValueError), self.owner() as conn:  # and a review is not proof of identity
            stage_verified_board(conn, 'ashby:example-group', employer_id=self.employer, actor='owner:test')
        with self.collector() as conn:
            record_board_evidence(conn, store.rid, 'ashby:example-group')
        with self.owner() as conn:
            sid = stage_verified_board(conn, 'ashby:example-group', employer_id=self.employer, actor='owner:test')
        check = self.validate(sid, 'example-group')
        self.assertEqual(self.status(sid), 'candidate')
        last = self.review(rid, 'disputed', last)
        with self.owner() as conn:
            with self.assertRaisesRegex(SourceCheckError, 'conflicting_registration_reviews'):
                activate_source(conn, sid, check, actor='owner:test')
        self.assertEqual(self.status(sid), 'candidate')
        self.review(rid, 'accepted', last)
        with self.owner() as conn:
            self.assertEqual(activate_source(conn, sid, check, actor='owner:test')['status'], 'monitored')

    def test_dispute_recorded_between_the_check_and_the_activation(self):
        rid, review, sid = self.staged()
        real = endpoints.activate_source

        def slower_than_the_owner(conn, *args, **kw):
            self.review(rid, 'disputed', review)
            return real(conn, *args, **kw)
        with patch.object(auto_activation, 'activate_source', slower_than_the_owner):
            report = self.activate()
        self.assertEqual((report['activated'], report['deferral_reasons']), ([], {'conflicting_registration_reviews': 1}))
        self.assertEqual(self.status(sid), 'candidate')

    def test_dispute_waits_for_an_activation_in_progress(self):
        """Either the dispute is seen, or the activation was already complete. The two never overlap."""
        rid, review, sid = self.staged()
        check = self.scalar("SELECT id FROM jobwatch.collection_runs WHERE source_id=%s AND mode='validate'", (sid,))
        done = threading.Event()

        def dispute():
            self.review(rid, 'disputed', review)
            done.set()
        with self.owner() as conn:
            with conn.transaction():
                activate_source(conn, sid, check, actor='owner:test')
                t = threading.Thread(target=dispute)
                t.start()
                self.assertFalse(done.wait(1.0), 'the dispute was committed while the activation was still open')
            t.join(10)
        self.assertTrue(done.is_set())
        self.assertEqual(self.status(sid), 'monitored')

    def test_paused_source_is_not_resumed_against_a_dispute(self):
        rid, review, sid = self.staged()
        self.assertEqual(len(self.activate()['activated']), 1)
        with self.owner() as conn:
            deactivate_auto_source(conn, sid, reason='synthetic failure')
        review = self.review(rid, 'disputed', review)
        with self.owner() as conn:
            with self.assertRaisesRegex(SourceCheckError, 'conflicting_registration_reviews'):
                reactivate_auto_source(conn, sid, reason='endpoint_recovered')
        self.assertEqual(self.status(sid), 'paused')
        self.review(rid, 'accepted', review)
        with self.owner() as conn:
            self.assertEqual(reactivate_auto_source(conn, sid, reason='settled')['status'], 'monitored')

    def test_late_dispute_on_a_monitored_source_is_reported_and_never_pauses_it(self):
        rid, review, sid = self.staged()
        self.assertEqual(len(self.activate()['activated']), 1)
        self.review(rid, 'disputed', review)
        with self.collector() as conn:  # the role of the daily report's service
            report = deactivation_report(conn)
        self.assertEqual(report['identity_attention'], [{'source_id': sid, 'board_key': 'ashby:acme', 'reasons': ['conflicting_registration_reviews']}])
        self.assertEqual((report['flagged'], report['paused']), ([], []))
        self.assertEqual(self.status(sid), 'monitored')

    def test_activation_from_the_sql_cookbook_is_only_for_sources_the_owner_mapped(self):
        text = (Path(__file__).resolve().parents[2] / 'sql/postgresql/operational_queries.sql').read_text()
        update = 'UPDATE jobwatch.sources s SET endpoint_checked_at' + text.split('UPDATE jobwatch.sources s SET endpoint_checked_at', 1)[1].split(';', 1)[0]
        _, _, sid = self.staged()
        run = self.scalar('SELECT id FROM jobwatch.collection_runs WHERE source_id=%s ORDER BY run_order DESC LIMIT 1', (sid,))
        for mapped_by_owner in (False, True):
            if mapped_by_owner:
                with self.target.connect() as conn, conn.transaction():
                    actor(conn)
                    conn.execute("UPDATE jobwatch.sources SET discovered_by='manual' WHERE id=%s", (sid,))
            with self.owner() as conn, conn.transaction():
                actor(conn)
                done = conn.execute(update.replace(":'source_id'", f"'{sid}'").replace(":'check_run'", f"'{run}'")).fetchall()
            self.assertEqual(len(done), int(mapped_by_owner))

    def test_identity_and_scope_are_checked_again_at_activation(self):
        _, _, sid = self.staged()
        for change, restore, reason in (("identity_status='hosted_link_only'", "identity_status='verified_official_link'", 'identity_not_verified_official'),
                                        ("official_website='https://other.example'", "official_website='https://www.example.org/'", 'independent_identity_required'),
                                        ("region='eu'", "region='global'", 'source_scope_changed')):
            with self.target.connect() as conn:
                conn.execute(f"UPDATE jobwatch.discovered_boards SET {change} WHERE board_key='ashby:acme'")
            self.assertEqual(self.activate()['deferral_reasons'], {reason: 1})
            with self.target.connect() as conn:
                conn.execute(f"UPDATE jobwatch.discovered_boards SET {restore} WHERE board_key='ashby:acme'")
        self.assertEqual(self.status(sid), 'candidate')
        self.assertEqual(len(self.activate()['activated']), 1)

    def test_manual_source_needs_no_board_identity_but_respects_a_dispute(self):
        with self.owner() as conn, conn.transaction():
            actor(conn)
            sid = conn.execute("""INSERT INTO jobwatch.sources(provider,board,employer_id,validation_url,mapping_verified_at,mapping_verified_by,mapping_evidence)
                VALUES ('ashby','acme',%s,%s,now(),'owner:test','Owner checked the careers page') RETURNING id""", (self.employer, SITE)).fetchone()['id']
        rid = self.register()  # a dataset names the same board; its row alone changes nothing
        check = self.validate(sid)
        review = self.review(rid, 'disputed', None)
        with self.owner() as conn, self.assertRaisesRegex(SourceCheckError, 'conflicting_registration_reviews'):
            activate_source(conn, sid, check, actor='owner:test')
        self.review(rid, 'rejected', review)  # the owner's own mapping does not rest on the rejected row
        with self.owner() as conn:
            self.assertEqual(activate_source(conn, sid, check, actor='owner:test')['status'], 'monitored')


class EvidenceTests(Workflow):
    def test_weaker_result_does_not_replace_proof(self):
        key = self.directory_board(**self.verified())
        for status in ('unverified_js_or_blocked', 'hosted_link_only'):
            with self.collector() as conn:
                save_identity(conn, key, ('ashby', 'acme', 'global'), IdentityCheckResult(status, evidence='Later failure', checked_at='2026-12-21T00:00:00+00:00'))
            row = self.board()
            self.assertEqual((row['identity_status'], row['identity_evidence'], row['careers_url']),
                             ('verified_official_link', 'Synthetic two-way link', SITE + 'careers'))
        with self.collector() as conn:  # newer proof still replaces older proof
            save_identity(conn, key, ('ashby', 'acme', 'global'), IdentityCheckResult('verified_official_link', SITE, SITE + 'jobs', 'New link', '2026-12-22T00:00:00+00:00'))
        self.assertEqual(self.board()['careers_url'], SITE + 'jobs')

    def test_probe_keeps_the_verified_website_and_scope(self):
        key = self.directory_board('acme', provider='greenhouse', **self.verified())
        job = {'id': 1, 'internal_job_id': 1, 'title': 'Graduate Engineer', 'content': 'x', 'location': {'name': 'London'},
               'absolute_url': 'https://job-boards.eu.greenhouse.io/acme/jobs/1'}
        import json
        probe = probe_ats_board('greenhouse', 'acme', get_bytes=lambda url, **_: (200, json.dumps({'jobs': [job], 'meta': {'total': 1}}).encode(), url))
        import dataclasses
        with self.collector() as conn:
            record_board_probe(conn, dataclasses.replace(probe, hosted_website='https://declared.example/'), observed_at=AT + timedelta(days=1))
        row = self.board(key)
        self.assertEqual((row['official_website'], row['region'], row['identity_status']), (SITE, 'global', 'verified_official_link'))
        self.assertEqual(row['total_vacancies'], 1)

    def test_name_inconsistent_website_is_not_proof(self):
        pages = {ASHBY + 'platformsh': b'{"publicWebsite":"https://upsun.example/"}', 'https://upsun.example/': f'<a href="{ASHBY}platformsh">Jobs</a>'.encode()}
        get = lambda url, **_: (200, pages[url], url) if url in pages else (404, b'', url)
        self.assertEqual(verify_board_identity('ashby', 'platformsh', get_bytes=get, company_hint='platformsh').status, 'domain_mismatch')
        self.assertEqual(verify_board_identity('ashby', 'platformsh', get_bytes=get, company_hint='Upsun').status, 'verified_official_link')
        # The owner already records this website for an employer, so the name says nothing new.
        self.assertEqual(verify_board_identity('ashby', 'platformsh', get_bytes=get, company_hint='platformsh', known_websites=('https://www.upsun.example/jobs',)).status, 'verified_official_link')


class EmployerTests(Workflow):
    def resolve(self, key='ashby:acme', slug='acme'):
        with self.owner() as conn:
            return resolve_board_employer(conn, conn.execute('SELECT * FROM jobwatch.discovered_boards WHERE board_key=%s', (key,)).fetchone(), slug)

    def test_verified_website_finds_the_recorded_employer(self):
        self.set_site('https://careers.example.org/', 'Example Group')
        self.directory_board('acme', 'Example Jobs', **self.verified())
        self.assertEqual(self.resolve(slug='example-jobs'), (self.employer, None))
        with self.owner() as conn:
            report = stage_auto_candidates(conn, dry_run=False)
        self.assertEqual(len(report['staged']), 1)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.employers'), 1)

    def test_employers_sharing_a_website_need_a_review(self):
        self.set_site(SITE, 'Example Group')
        bank = self.employer_row('example-bank', 'Example Bank', 'https://bank.example.org/careers')
        self.directory_board('acme', 'Example Jobs', **self.verified())
        self.assertEqual(self.resolve(slug='example-jobs'), (None, 'employer_domain_ambiguous'))
        with self.collector() as conn:
            conn.execute("UPDATE jobwatch.discovered_boards SET company_hint='Example Bank'")
        self.assertEqual(self.resolve(slug='example-bank'), (bank, None))

    def test_name_and_website_that_point_to_different_employers(self):
        self.set_site(SITE, 'Example Group')
        self.employer_row('acme', 'Acme', 'https://acme.example/')
        self.directory_board('acme', 'Acme', **self.verified())
        self.assertEqual(self.resolve(), (None, 'employer_collision_without_domain_proof'))

    def test_careers_page_on_a_subdomain_of_the_named_website(self):
        rid = self.register()
        self.review(rid, 'accepted', None)
        self.set_site('https://www.example.org/')
        self.directory_board('acme', 'Test', **self.verified('https://example.org/', 'https://careers.example.org/jobs'))
        self.assertEqual(self.resolve(), (self.employer, None))
        self.directory_board('acme', 'Test', **self.verified('https://one.github.io/', 'https://two.github.io/jobs'))
        self.assertEqual(self.resolve(), (None, 'independent_identity_required'))

    def test_recorded_board_address_is_not_a_website(self):
        """An employer whose recorded careers page is the board itself: no proof on its own, but it says whose board it is once proven."""
        self.set_site(ASHBY + 'acme', 'Fifty One Degrees')
        with self.collector() as conn, self.assertRaises(ValueError):
            discovery_plan(conn, self.employer)
        self.directory_board('acme', '51d', identity_status='hosted_link_only', identity_checked_at=AT, identity_evidence='x', official_website=SITE)
        self.assertEqual(self.resolve(slug='51d'), (None, 'independent_identity_required'))
        self.directory_board('acme', '51d', **self.verified())
        self.assertEqual(self.resolve(slug='51d'), (self.employer, None))

    def test_activation_marks_an_unchecked_employer_as_listed(self):
        self.staged()
        self.assertEqual(self.scalar('SELECT watch_status FROM jobwatch.employers'), 'unverified')
        self.assertEqual(len(self.activate()['activated']), 1)
        self.assertEqual(self.scalar('SELECT watch_status FROM jobwatch.employers'), 'listed_in_feed')
