"""M5 persistence on the verified disposable PG17 harness."""
import importlib.util
import unittest
from support import DatabaseTest,actor
from jobwatch.postgres.publisher import Collector

AVAILABLE=all(importlib.util.find_spec(x) for x in ('hamilton','cassis','bs4','yaml'))
if AVAILABLE:
    from jobwatch.analysis.postgres import analyse_retained_version,analyse_version,replay_retained_versions
    from jobwatch.analysis.common import AnalysisError


@unittest.skipUnless(AVAILABLE,'Install .[analysis]')
class RetainedAnalysisIntegrationTests(DatabaseTest):
    def test_backfill_preserves_source_and_actual_record_cutoff(self):
        key,vid,_=self.seed(evidence={'id':'1','content':'<p>Required: 2:1</p><p>Application deadline: 29 November 2027</p>'})
        collector=Collector(self.target.config('jobwatch_collector'),actor='collector:m5-test')
        before=self.scalar("SELECT clock_timestamp()")
        digest=self.scalar('SELECT evidence_sha256 FROM jobwatch.posting_versions WHERE id=%s',(vid,))
        with self.assertRaises(AnalysisError):
            analyse_version(collector,vid)
        report=analyse_retained_version(collector,vid)
        self.assertEqual(report['failures'],{})
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifacts'),5)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.document_versions WHERE retained_posting_version_id=%s',(vid,)),1)
        for table in ('execution_input_captures','captured_representations','listing_observations','fetch_attempts','verifications'):
            self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.'+table),0)
        with self.target.connect('jobwatch_owner') as conn:
            claims=conn.execute('SELECT * FROM jobwatch.research_listing_claims WHERE version_id=%s ORDER BY family',(vid,)).fetchall()
            self.assertEqual(len(claims),2)
            self.assertTrue(all(c['recorded_at']>before for c in claims))
            self.assertEqual(claims[0]['classification_code'],'UK_2_1')
            self.assertEqual(claims[1]['normalised_value'],'2027-11-29')
            self.assertEqual(conn.execute('SELECT count(*) AS n FROM jobwatch.research_listing_claims WHERE recorded_at<=%s',(before,)).fetchone()['n'],0)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM jobwatch.research_listing_analysis WHERE analysis_evidence_basis='retained_record_only'").fetchone()['n'],2)
            supports=conn.execute('SELECT * FROM jobwatch.research_claim_support WHERE version_id=%s',(vid,)).fetchall()
            self.assertGreaterEqual(len(supports),4)
            self.assertTrue(all(s['retained_digest']==digest and s['field_path']=='/content' for s in supports))
            # Retained observations are not reconstructed from later processing.
            self.assertEqual(conn.execute('SELECT count(*) AS n FROM jobwatch.research_listing_observations').fetchone()['n'],0)
        again=analyse_retained_version(collector,vid)
        self.assertFalse(any(e['outcome']=='executed' for e in again['executions']))
        self.assertEqual(self.scalar('SELECT evidence_sha256 FROM jobwatch.posting_versions WHERE id=%s',(vid,)),digest)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.posting_versions'),1)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.research_listing_claims'),2)
        revised=analyse_retained_version(collector,vid,grade_codes={'2:1':'REVISED'})
        self.assertEqual([e['node'] for e in revised['executions'] if e['outcome']=='executed'],['qualification'])
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.research_listing_claims'),3)

    def test_invalid_identity_never_creates_document(self):
        key,vid,_=self.seed(evidence={'id':'wrong','content':'Required: 2:1'})
        collector=Collector(self.target.config('jobwatch_collector'),actor='collector:m5-test')
        with self.assertRaisesRegex(AnalysisError,'identity_mismatch'):
            analyse_retained_version(collector,vid)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.document_versions'),0)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifacts'),0)

    def test_frozen_batch_refuses_bad_digest_before_any_write(self):
        key,vid,_=self.seed(evidence={'id':'1','content':'Required: 2:1'})
        collector=Collector(self.target.config('jobwatch_collector'),actor='collector:m5-test')
        item={'version_id':str(vid),'route':'retained_only','evidence_sha256':'0'*64}
        with self.assertRaisesRegex(AnalysisError,'replay_manifest_digest_mismatch'):
            replay_retained_versions(collector,[item])
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.document_versions'),0)
        item['evidence_sha256']=self.scalar('SELECT evidence_sha256 FROM jobwatch.posting_versions WHERE id=%s',(vid,))
        self.assertEqual(replay_retained_versions(collector,[item])['counts'],{'completed':1})
        self.assertEqual(replay_retained_versions(collector,[item])['counts'],{'completed':1})
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifacts'),5)
