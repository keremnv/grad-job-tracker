"""The proposed identity history (sql/postgresql/proposals), applied after the packaged migrations. Synthetic, no network."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

import psycopg

from support import DatabaseTest, Target
from jobwatch.discovery.directory_discovery import IdentityCheckResult
from jobwatch.postgres import schema_contract
from jobwatch.postgres.auto_activation import deactivate_auto_source, deactivation_report, reactivate_auto_source, stage_auto_candidates
from jobwatch.postgres.directory_discovery import run_discovery_cycle
from jobwatch.postgres.endpoints import SourceCheckError, activate_source
from jobwatch.postgres.identity_history import IDENTITY_TABLES, decide_review, request_review
from jobwatch.postgres.migrate import Migration, load_migrations, migrate
from jobwatch.postgres.source_registration import save_identity, stage_verified_board
from test_identity_reconciliation import ASHBY, AT, SITE, Workflow

PROPOSAL = Path(__file__).resolve().parents[2] / 'sql/postgresql/proposals/identity_history.sql'


def with_proposal():
    """The packaged migrations plus the proposal at the next free number, as integration would have it."""
    packaged, raw = load_migrations(), PROPOSAL.read_bytes()
    n = packaged[-1].version + 1
    return packaged + [Migration(n, f'{n:04d}_identity_history.sql', sha256(raw).hexdigest(), raw.decode())]


def adopted():
    """Patches that make backup and import checks expect the proposal."""
    plan = with_proposal()
    return (patch.object(schema_contract, 'load_migrations', return_value=plan),
            patch.dict(schema_contract.ADDITIONS, {plan[-1].version: IDENTITY_TABLES}))


class HistoryTests(Workflow):
    @classmethod
    def setUpClass(cls):
        cls.target = Target.verified()
        cls.target.reset_schema()
        with cls.target.connect() as conn:
            migrate(conn, with_proposal())

    def save(self, status, outcome, reason, days=0, website=SITE, key='ashby:acme'):
        with self.collector() as conn:
            return save_identity(conn, key, tuple(key.split(':')) + ('global',), IdentityCheckResult(status, website, SITE if outcome == 'verified' else '',
                'Synthetic', (AT + timedelta(days=days)).isoformat(), 2, 100, outcome, reason))

    def state(self, key='ashby:acme'):
        with self.owner() as conn:
            return conn.execute('SELECT * FROM jobwatch.board_identity_state WHERE board_key=%s', (key,)).fetchone()

    def decide(self, decision, website=SITE, **kw):
        s = self.state()
        with self.owner() as conn:
            return decide_review(conn, **{'review_id': s['identity_review_id'], 'decision': decision, 'official_website': website, 'wording': 'Synthetic check',
                'checked_at': AT, 'actor': 'owner:test', 'expected_decision_id': s['identity_decision_id'], **kw})

    def deferred(self):
        with self.owner() as conn:
            report = stage_auto_candidates(conn)
        return {d['board_key']: d['reasons'] for d in report['deferred']}.get('ashby:acme', [])

    def test_failed_checks_reach_the_owner_whose_answer_supplies_identity_only(self):
        self.directory_board()
        for days in (0, 14, 44):
            self.save('hosted_link_only', 'not_corroborated', 'careers_not_corroborated', days)
            self.assertIn('identity_retry_pending' if days < 44 else 'identity_review_open', self.deferred())
        self.assertEqual((self.state()['review_open'], self.state()['identity_failure_streak']), (True, 3))
        with self.assertRaisesRegex(ValueError, 'own website'):
            self.decide('confirm', ASHBY + 'acme')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.decide('confirm', expected_decision_id=99)
        self.decide('confirm')
        self.assertEqual(self.deferred(), [])
        with self.owner() as conn:
            sid = stage_auto_candidates(conn, dry_run=False)['staged'][0]['source_id']
        self.assertEqual(self.scalar('SELECT mapping_evidence FROM jobwatch.sources WHERE id=%s', (sid,)), 'Owner decision 1: Synthetic check')
        self.assertEqual(self.activate()['activated'], [])  # still needs a validated endpoint
        self.validate(sid)
        self.assertEqual(len(self.activate()['activated']), 1)
        self.assertEqual(self.board()['identity_status'], 'hosted_link_only')  # the evidence itself is not rewritten
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.owner_audit WHERE table_name='identity_decisions' AND actor='owner:test'"), 1)

    def test_confirmation_does_not_override_a_registration_dispute(self):
        rid = self.register()
        self.directory_board('acme', 'Test')
        self.save('domain_mismatch', 'ambiguous', 'domain_name_mismatch')
        self.decide('confirm')
        self.review(rid, 'disputed', None)
        self.assertEqual(self.deferred(), ['conflicting_registration_reviews'])

    def test_rejection_outlasts_later_proof_until_the_owner_answers_again(self):
        self.directory_board()
        self.save('verified_official_link', 'verified', 'board_referenced')
        self.assertEqual(self.deferred(), [])
        with self.owner() as conn:
            request_review(conn, 'ashby:acme', actor='owner:test')
        self.assertIn('identity_review_open', self.deferred())
        first = self.decide('reject')
        self.save('verified_official_link', 'verified', 'board_referenced', 1)
        self.assertIn('identity_owner_rejected', self.deferred())
        self.decide('confirm', expected_decision_id=first)  # corrects the answer; both stay on record
        self.assertEqual(self.deferred(), [])
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.identity_decisions'), 2)

    def test_question_raised_after_staging_blocks_every_activation_path(self):
        self.set_site(SITE, 'Acme')
        self.directory_board()
        self.save('verified_official_link', 'verified', 'board_referenced')
        with self.owner() as conn:
            sid = stage_auto_candidates(conn, dry_run=False)['staged'][0]['source_id']
        check = self.validate(sid)
        self.save('domain_mismatch', 'ambiguous', 'domain_name_mismatch', 1)
        self.assertEqual(self.board()['identity_status'], 'verified_official_link')
        self.assertEqual(self.activate()['deferral_reasons'], {'identity_review_open': 1})
        with self.owner() as conn, self.assertRaisesRegex(SourceCheckError, 'identity_review_open'):
            activate_source(conn, sid, check, actor='owner:test')
        with self.owner() as conn, self.assertRaisesRegex(ValueError, 'identity_review_open'):
            stage_verified_board(conn, 'ashby:acme', employer_id=self.employer, actor='owner:test')
        self.save('verified_official_link', 'verified', 'board_referenced', 2)  # later proof settles an unanswered question
        self.assertEqual(len(self.activate()['activated']), 1)
        with self.owner() as conn:
            deactivate_auto_source(conn, sid, reason='synthetic')
        self.save('domain_mismatch', 'ambiguous', 'domain_name_mismatch', 3)
        with self.owner() as conn:  # an open question is no contradiction, so the pause stays reversible
            self.assertEqual(reactivate_auto_source(conn, sid, reason='recovered')['status'], 'monitored')
            deactivate_auto_source(conn, sid, reason='synthetic')
        self.decide('reject')
        with self.owner() as conn, self.assertRaisesRegex(SourceCheckError, 'identity_owner_rejected'):
            reactivate_auto_source(conn, sid, reason='recovered')
        self.save('domain_mismatch', 'ambiguous', 'domain_name_mismatch', 4)
        self.decide('confirm')
        with self.owner() as conn:
            reactivate_auto_source(conn, sid, reason='recovered')
        self.save('domain_mismatch', 'ambiguous', 'domain_name_mismatch', 5)
        self.decide('reject')
        with self.collector() as conn:  # rejected while monitored: reported, not paused
            self.assertEqual([a['reasons'] for a in deactivation_report(conn)['identity_attention']], [['identity_owner_rejected']])
        self.assertEqual(self.status(sid), 'monitored')

    def test_history_is_append_only_and_split_by_role(self):
        rid = self.register()
        self.review(rid, 'accepted', None)
        self.save('domain_mismatch', 'ambiguous', 'domain_name_mismatch')
        self.decide('reject')
        for table in ('identity_attempts', 'identity_reviews', 'identity_decisions', 'employer_registration_reviews'):
            for statement in (f'DELETE FROM jobwatch.{table}', f'UPDATE jobwatch.{table} SET recorded_at=now()' if table != 'identity_reviews' else
                              'UPDATE jobwatch.identity_reviews SET opened_at=now()'):
                self.rejected(psycopg.errors.ObjectNotInPrerequisiteState, statement)  # even the schema owner
                for role in ('jobwatch_owner', 'jobwatch_collector'):
                    self.rejected(psycopg.errors.InsufficientPrivilege, statement, user=role)
        self.rejected(psycopg.errors.InsufficientPrivilege, "INSERT INTO jobwatch.identity_decisions(identity_review,board_key,decision,official_website,wording,"
                      "checked_at,decided_by) VALUES (1,'ashby:acme','confirm','https://example.org/','x',now(),'x')", user='jobwatch_collector')
        self.rejected(psycopg.errors.InsufficientPrivilege, 'INSERT INTO jobwatch.identity_attempts(board_key) VALUES (\'x\')', user='jobwatch_owner')
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.owner_audit WHERE table_name='employer_registration_reviews'"), 1)
        with self.target.connect() as conn:  # nothing new for the online roles
            self.assertEqual(conn.execute("""SELECT count(*) n FROM information_schema.role_table_grants WHERE table_schema='jobwatch' AND table_name=ANY(%s)
                AND grantee NOT IN ('jobwatch_migrator','jobwatch_owner','jobwatch_collector')""", (list(IDENTITY_TABLES) + ['board_identity_state'],)).fetchone()['n'], 0)

    def cycle(self, web, days):
        with self.collector() as conn:
            return run_discovery_cycle(conn, refresh_directories=False, providers=('ashby',), max_boards=5, max_requests=20, delay_s=0,
                                       verify_identity_limit=5, get_bytes=web, pause=lambda _: None, now=AT + timedelta(days=days))

    def test_discovery_cycle_retries_when_due_and_remembers_a_rate_limit(self):
        self.directory_board(probe_status='unprobed')
        job = {'id': 'a1', 'title': 'Graduate Software Engineer', 'location': 'London, United Kingdom', 'isListed': True, 'descriptionHtml': 'Python',
               'jobUrl': ASHBY + 'acme/a1', 'applyUrl': ASHBY + 'acme/a1/application'}
        calls, answer = [], {'site': 503}

        def web(url, **_):
            calls.append(url)
            if 'api.ashbyhq.com' in url:
                return 200, json.dumps({'apiVersion': '1', 'jobs': [job]}).encode(), url
            if url == ASHBY + 'acme':
                return 200, b'{"publicWebsite":"https://acme.example/jobs"}', url
            return answer['site'], f'<a href="{ASHBY}acme">Jobs</a>'.encode() if answer['site'] == 200 else b'', url
        site = lambda: calls.count('https://acme.example/jobs')
        self.assertEqual(self.cycle(web, 0)['identity_checks'], {'hosted_link_only': 1})
        self.assertEqual(self.state()['last_outcome'], 'transient_error')
        checks = lambda: self.scalar('SELECT count(*) FROM jobwatch.identity_attempts')

        def again(days):  # probe the same board again, whatever the probe schedule says
            with self.collector() as conn:
                conn.execute("UPDATE jobwatch.discovered_boards SET last_probed_at=NULL,probe_status='unprobed'")
            return self.cycle(web, days)
        again(0.5)
        self.assertEqual((site(), checks()), (1, 1))  # not due before a day has passed
        answer['site'] = 429
        self.assertEqual(again(1)['identity_rate_limited'], 1)
        self.assertEqual((site(), checks(), self.state()['identity_failure_streak']), (2, 1, 1))  # a 429 is no failed check
        self.assertEqual(self.scalar("SELECT events FROM jobwatch.identity_host_cooldowns WHERE host='acme.example'"), 1)
        answer['site'] = 200
        again(2)
        self.assertEqual((self.board()['identity_status'], checks()), ('verified_official_link', 2))
        again(3)
        self.assertEqual(site(), 3)
        again(93)
        self.assertEqual(site(), 4)  # proof is repeated after 90 days

    def test_unchanged_feed_does_not_postpone_a_check_that_is_due(self):
        self.directory_board(last_etag='"v1"')
        self.save('hosted_link_only', 'transient_error', 'unreachable')
        from jobwatch.discovery.directory_discovery import BoardProbeResult
        unchanged = BoardProbeResult('ashby', 'acme', 'global', 304, 'unchanged_304', 0, 0, 0, 0, 0, 1, 0, 0.0, not_modified=True)
        web = lambda url, **_: (200, f'<a href="{ASHBY}acme">Jobs</a> "publicWebsite":"https://acme.example/jobs"'.encode(), url)
        with patch('jobwatch.postgres.directory_discovery.probe_ats_board', return_value=unchanged):
            self.assertEqual(self.cycle(web, 2)['identity_checks'], {'verified_official_link': 1})
        self.assertEqual(self.board()['total_vacancies'], 1)


class EarlierSchemaTests(Workflow):
    def test_without_the_proposal_each_board_is_checked_once(self):
        from jobwatch.postgres.identity_history import cooling_hosts, due, effective_board, installed
        self.directory_board()
        with self.collector() as conn:
            board = conn.execute('SELECT * FROM jobwatch.discovered_boards').fetchone()
            self.assertEqual((installed(conn), due(conn, board, AT), cooling_hosts(conn, AT), effective_board(conn, board)), (False, True, set(), (board, [])))
            save_identity(conn, 'ashby:acme', ('ashby', 'acme', 'global'), IdentityCheckResult('hosted_link_only', SITE, checked_at=AT.isoformat()))
            self.assertFalse(due(conn, conn.execute('SELECT * FROM jobwatch.discovered_boards').fetchone(), AT + timedelta(days=400)))


del DatabaseTest, Workflow  # imported base classes hold no tests of this module
