"""Opt-in real collector + real migrations + HTTPX mock transport; disposable PG only."""
import json
from pathlib import Path
from unittest.mock import patch

try:
    import httpx
except ImportError:
    httpx = None
import unittest

from jobwatch.postgres import acquisition
from jobwatch.postgres.publisher import Collector, CollectionError
from support import DatabaseTest, actor
from test_publisher import raw

M1 = Path(__file__).resolve().parents[2] / 'docs/ontology/m1'


@unittest.skipUnless(httpx, 'Install .[acquisition] to qualify M2 in the disposable PostgreSQL harness')
class AcquisitionTests(DatabaseTest):
    def setUp(self):
        super().setUp()
        with self.target.connect('jobwatch_owner') as conn, conn.transaction():
            actor(conn)
            conn.execute("""UPDATE jobwatch.sources SET status='monitored',
                validation_url='https://example.org',endpoint_checked_at=now(),
                mapping_verified_at=now(),mapping_verified_by='test',mapping_evidence='official page'
                WHERE id=%s""",(self.source,))
        self.client=Collector(self.target.config('jobwatch_collector'),actor='collector:m2-test')

    def response(self, rows=None, *, total=True, tag=None, status=200, body=None, headers=()):
        envelope={'jobs':[raw()] if rows is None else rows}
        if total:
            envelope['meta']={'total':len(envelope['jobs'])}
        payload=json.dumps(envelope,indent=2).encode()+b'\n' if body is None else body
        all_headers=[('content-type','application/json'),*headers]
        if tag:
            all_headers.append(('etag',tag))
        return httpx.Response(status,stream=httpx.ByteStream(payload),headers=all_headers)

    def transport(self, *responses):
        pending=list(responses)
        def request(req):
            # Network must be entirely outside publication/reservation transactions.
            with self.target.connect('postgres') as conn:
                self.assertEqual(conn.execute("""SELECT count(*) AS n FROM pg_stat_activity
                    WHERE application_name='jobwatch-runtime' AND state='idle in transaction'""").fetchone()['n'],0)
            self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.fetch_attempts WHERE outcome='reserved'"),1)
            item=pending.pop(0)
            return item(req) if callable(item) else item
        return httpx.MockTransport(request)

    def captured(self,*responses):
        rid,status=self.client.collect_source_captured(self.source,transport=self.transport(*responses))
        self.assertEqual(status,'published')
        return rid

    def audit(self):
        findings=(M1/'findings.sql').read_text().split(';',1)[1]
        with self.target.connect() as conn:
            self.assertEqual(conn.execute(findings).fetchall(),[])

    def test_repeat_revalidation_absence_reappearance_and_exact_evidence(self):
        data=self.response(tag='"first"')
        first=self.captured(data)
        second=self.captured(self.response(tag='"first"'))
        def not_modified(req):
            self.assertEqual(req.headers['if-none-match'],'"first"')
            return self.response(status=304,body=b'',tag='"first"')
        third=self.captured(not_modified)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.payloads'),1)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.captured_representations'),2)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.posting_versions'),1)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.listing_observations WHERE outcome='seen'"),3)
        self.assertEqual(self.scalar('SELECT count(DISTINCT seen_version) FROM jobwatch.listing_observations'),1)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.fetch_attempts WHERE revalidated_representation IS NOT NULL"),1)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.document_versions WHERE retained_posting_version_id IS NOT NULL"),1)
        empty=self.captured(self.response([],tag='"empty"'))
        self.assertEqual(self.scalar('SELECT status FROM jobwatch.postings'),'not_seen')
        self.assertEqual(self.scalar('SELECT last_seen_run_id FROM jobwatch.postings'),third)
        self.assertEqual(self.scalar("SELECT outcome FROM jobwatch.listing_observations WHERE run_ref=%s",(str(empty),)),'absent_in_scope')
        self.captured(self.response(tag='"first"'))
        self.assertEqual(self.scalar('SELECT status FROM jobwatch.postings'),'listed')
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.payloads'),2)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.verifications'),0)
        self.audit()

    def test_failure_and_positive_only_are_not_absence(self):
        self.captured(self.response())
        for response in (self.response(body=b'{broken'),self.response(status=429,body=b'rate limited'),
                         self.response(body=b'{"jobs":[],"meta":{"total":3}}')):
            with self.assertRaises(CollectionError) as caught:
                self.client.collect_source_captured(self.source,transport=self.transport(response))
            self.assertEqual(caught.exception.outcome,'failed')
        self.captured(self.response([],total=False))
        self.assertEqual(self.scalar('SELECT status FROM jobwatch.postings'),'listed')
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.listing_observations WHERE outcome='inadequate_coverage'"),4)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.coverage_assessments WHERE absence_safe"),1)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.captured_representations'),5)
        self.audit()

    def test_invalid_304_falls_back_and_records_both_attempts(self):
        self.captured(self.response(tag='"v1"'))
        def fallback(req):
            self.assertNotIn('if-none-match',req.headers)
            return self.response([],tag='"v2"')
        rid=self.captured(self.response(status=304,body=b'',tag='"wrong"'),fallback)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.fetch_attempts WHERE run=%s',(str(rid),)),2)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.captured_representations'),2)
        self.assertEqual(self.scalar('SELECT status FROM jobwatch.postings'),'not_seen')
        self.audit()

    def test_superseded_capture_and_retry_do_not_duplicate_projection(self):
        older=self.client.register(self.source,capture_http=True)
        newer=self.client.register(self.source,capture_http=True)
        a=acquisition.collect(self.client,older,transport=self.transport(self.response()))
        b=acquisition.collect(self.client,newer,transport=self.transport(self.response([])))
        self.assertEqual(self.client.publish(b),'published')
        self.assertEqual(self.client.publish(b),'published')
        self.assertEqual(self.client.publish(a),'superseded')
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.postings'),0)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.coverage_assessments'),2)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.captured_representations'),2)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.acquisition_runs WHERE publication_status='superseded'"),1)
        self.audit()

    def test_scope_change_does_not_certify_absence_and_legacy_stays_unchanged(self):
        # Existing publisher registration is deliberately noncomparable.
        from jobwatch.postgres.collection import fetch
        old=self.client.register(self.source,request_version='older-contract')
        obs=fetch(old,get_json=lambda _: {'jobs':[raw()],'meta':{'total':1}})
        self.assertEqual(self.client.publish(obs),'published')
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.acquisition_runs'),0)
        rid=self.captured(self.response([]))
        self.assertEqual(self.scalar('SELECT status FROM jobwatch.postings'),'listed')
        self.assertFalse(self.scalar('SELECT absence_safe FROM jobwatch.collection_runs WHERE id=%s',(rid,)))
        self.assertEqual(self.scalar('SELECT enumeration FROM jobwatch.coverage_assessments'),'complete_under_contract')
        self.assertEqual(self.scalar('SELECT outcome FROM jobwatch.listing_observations'),'inadequate_coverage')
        self.audit()

    def test_partial_stream_is_preserved_but_not_published(self):
        self.captured(self.response())
        class Broken(httpx.SyncByteStream):
            def __iter__(self):
                yield b'{"jobs":'
                raise httpx.ReadError('secret provider diagnostic')
        with self.assertRaises(CollectionError) as caught:
            self.client.collect_source_captured(self.source,transport=self.transport(
                httpx.Response(200,headers={'content-type':'application/json'},stream=Broken())))
        self.assertEqual(caught.exception.outcome,'failed')
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.captured_representations WHERE completeness='partial'"),1)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.coverage_assessments WHERE capture_validity='partial'"),1)
        self.assertEqual(bytes(self.scalar("""SELECT p.stored_bytes FROM jobwatch.payloads p
                    JOIN jobwatch.captured_representations c ON c.payload=p.sha256 WHERE c.completeness='partial'""")),b'{"jobs":')
        self.assertEqual(self.scalar('SELECT status FROM jobwatch.postings'),'listed')
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.listing_observations WHERE outcome='inadequate_coverage'"),1)
        self.audit()

    def test_uncertain_publication_commit_reconciles_without_duplicate_receipts(self):
        import psycopg
        run=self.client.register(self.source,capture_http=True)
        obs=acquisition.collect(self.client,run,transport=self.transport(self.response()))
        original=self.client._publish_once
        def lost(batch):
            original(batch)
            raise psycopg.OperationalError('lost acknowledgement')
        with patch.object(self.client,'_publish_once',side_effect=lost) as mocked:
            self.assertEqual(self.client.publish(obs),'published')
            self.assertEqual(mocked.call_count,3)
        for table in ('acquisition_runs','fetch_attempts','captured_representations','coverage_assessments',
                      'listing_observations','posting_versions','posting_events'):
            self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.'+table),1)
        self.audit()

    def test_privileges_and_terminal_receipts(self):
        import psycopg
        self.captured(self.response())
        self.rejected(psycopg.errors.InsufficientPrivilege,'UPDATE jobwatch.payloads SET stored_bytes=stored_bytes',
                      user='jobwatch_collector')
        self.rejected(psycopg.errors.InsufficientPrivilege,'DELETE FROM jobwatch.listing_observations',user='jobwatch_collector')
        self.rejected(psycopg.errors.CheckViolation,"UPDATE jobwatch.fetch_attempts SET outcome='response'",user='jobwatch_collector')
        self.rejected(psycopg.errors.CheckViolation,"UPDATE jobwatch.acquisition_runs SET status='completed'",user='jobwatch_collector')
        self.rejected(psycopg.errors.InsufficientPrivilege,'SELECT * FROM jobwatch.payloads',user='jobwatch_chat_readonly')
