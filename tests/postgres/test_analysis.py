"""M2 -> actual Hamilton/Cassis -> actual M3 DB adapter, disposable harness only."""
import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from support import DatabaseTest,actor
from jobwatch.postgres.publisher import Collector

AVAILABLE=all(importlib.util.find_spec(x) for x in ('httpx','hamilton','cassis','bs4','yaml'))
if AVAILABLE:
    import httpx
    from jobwatch.analysis.postgres import analyse_version,load_source
    from jobwatch.analysis.common import AnalysisError
    from test_publisher import raw

CONTROL='<h2>Requirements</h2><p>Required: 2:1</p><h2>Key dates</h2><p>Application deadline: 29th November 2027<br>Start date: June 2028</p>'
M1=Path(__file__).resolve().parents[2]/'docs/ontology/m1'


@unittest.skipUnless(AVAILABLE,'Install .[acquisition,analysis] to qualify the M3 vertical slice')
class AnalysisIntegrationTests(DatabaseTest):
    def setUp(self):
        super().setUp()
        with self.target.connect('jobwatch_owner') as conn,conn.transaction():
            actor(conn)
            conn.execute("""UPDATE jobwatch.sources SET status='monitored',validation_url='https://example.org',
                endpoint_checked_at=now(),mapping_verified_at=now(),mapping_verified_by='test',
                mapping_evidence='official page' WHERE id=%s""",(self.source,))
        self.client=Collector(self.target.config('jobwatch_collector'),actor='collector:m3-test')

    def capture(self,content,tag='"v1"'):
        body=json.dumps({'jobs':[raw(description=content)],'meta':{'total':1}},indent=2).encode()
        transport=httpx.MockTransport(lambda _:httpx.Response(200,headers={'content-type':'application/json','etag':tag},
                                                              stream=httpx.ByteStream(body)))
        self.assertEqual(self.client.collect_source_captured(self.source,transport=transport)[1],'published')
        return self.scalar('SELECT current_version_id FROM jobwatch.postings')

    def audit(self):
        with self.target.connect() as conn:
            self.assertEqual(conn.execute((M1/'findings.sql').read_text().split(';',1)[1]).fetchall(),[])

    def test_real_dag_persistence_and_selective_invalidation(self):
        vid=self.capture(CONTROL)
        result=analyse_version(self.client,vid)
        self.assertEqual(result['failures'],{})
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifacts'),5)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifact_inputs'),5)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.assertions'),3)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.timing_claims'),2)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.qualification_claims'),1)
        self.assertEqual(self.scalar("SELECT normalised_value FROM jobwatch.timing_claims WHERE precision_label='month'"),'2028-06')
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.timing_claims WHERE precision_label='month' AND earliest IS NULL AND latest IS NULL"),1)
        with self.target.connect() as conn:
            saved=load_source(conn,vid)
            self.assertEqual(saved['member_path'],'/jobs/0')
            self.assertEqual(saved['record']['content'],CONTROL)
            self.assertEqual(conn.execute("""SELECT count(*) AS n FROM jobwatch.evidence_locators e
               JOIN jobwatch.document_versions d ON d.document_version_id=e.document
               JOIN jobwatch.payloads p ON p.sha256=d.payload
               WHERE e.offset_unit='unicode_codepoint' AND substring(convert_from(p.stored_bytes,'UTF8')
                    FROM e.start_offset+1 FOR e.end_offset-e.start_offset) IS DISTINCT FROM e.exact_quote""").fetchone()['n'],0)
        before=self.scalar('SELECT count(*) FROM jobwatch.fetch_attempts')
        again=analyse_version(self.client,vid)
        self.assertFalse(any(e['outcome']=='executed' for e in again['executions']))
        revised=analyse_version(self.client,vid,grade_codes={'2:1':'REVISED_CODE'})
        self.assertEqual([e['node'] for e in revised['executions'] if e['outcome']=='executed'],['qualification'])
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifacts'),6)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifact_inputs'),7)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.assertions'),4)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.timing_claims'),2)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.fetch_attempts'),before)
        self.audit()

    def test_review_envelopes_and_zero_candidate_success(self):
        vid=self.capture('<h2>Placement only</h2><p>Application deadline: 25 January 2027</p><p>Required: 2:1 or 2:2 with experience</p>')
        result=analyse_version(self.client,vid)
        self.assertEqual(result['failures'],{})
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.assertions'),0)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifacts'),5)
        self.assertEqual(len(result['results']['qualification']['unresolved']),2)
        self.assertTrue(result['results']['timing']['candidates'][0]['review_reasons'])
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_failures'),0)
        self.assertFalse(any(e['outcome']=='executed' for e in analyse_version(self.client,vid)['executions']))
        self.audit()

    def test_new_version_preserves_prior_claims_and_repeated_sightings(self):
        old=self.capture(CONTROL)
        analyse_version(self.client,old)
        cutoff=self.scalar('SELECT clock_timestamp()')
        repeat=self.capture(CONTROL)
        self.assertEqual(old,repeat)
        self.assertFalse(any(e['outcome']=='executed' for e in analyse_version(self.client,repeat)['executions']))
        new=self.capture(CONTROL.replace('29th November','30th November'),tag='"v2"')
        self.assertNotEqual(old,new)
        self.assertFalse(analyse_version(self.client,new)['failures'])
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifacts'),10)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.assertions WHERE about=%s',(old,)),3)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.assertions WHERE about=%s',(new,)),3)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.assertions WHERE recorded_at<=%s',(cutoff,)),3)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.listing_observations'),3)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.verifications'),0)
        self.audit()

    def test_failed_analysis_is_independent_and_retriable(self):
        vid=self.capture(CONTROL)
        from jobwatch.analysis import mappings
        original=mappings.mapped
        def fail(projection,annotated_document,family,contract,grade_codes=None):
            if family=='qualification':
                raise AnalysisError('injected')
            return original(projection,annotated_document,family,contract,grade_codes)
        with patch.object(mappings,'mapped',side_effect=fail):
            result=analyse_version(self.client,vid)
        self.assertEqual(result['failures'],{'qualification':'analysis_failed'})
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_failures'),1)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.timing_claims'),2)
        self.assertEqual(self.scalar('SELECT status FROM jobwatch.postings'),'listed')
        result=analyse_version(self.client,vid)
        self.assertEqual(result['failures'],{})
        self.assertEqual([e['node'] for e in result['executions'] if e['outcome']=='executed'],['qualification'])
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifacts'),5)
        self.audit()

    def test_immutable_artifacts_and_no_legacy_fabrication(self):
        import psycopg
        key,vid,_=self.seed()
        with self.assertRaises(AnalysisError):
            analyse_version(self.client,vid)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifacts'),0)
        for user in ('jobwatch_owner','jobwatch_collector'):
            for statement in ('UPDATE jobwatch.analysis_artifacts SET output=output','DELETE FROM jobwatch.analysis_failures',
                              'UPDATE jobwatch.assertions SET scope_text=scope_text'):
                self.rejected(psycopg.errors.InsufficientPrivilege,statement,user=user)
