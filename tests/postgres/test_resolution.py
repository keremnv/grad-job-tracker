"""M4 real DB adapter tests, using only the disposable PostgreSQL harness."""
import importlib.util
import unittest
from support import DatabaseTest,actor
from jobwatch.postgres.publisher import Collector
from jobwatch.analysis.common import digest

AVAILABLE=all(importlib.util.find_spec(x) for x in ('hamilton','cassis','bs4','yaml','httpx'))
if AVAILABLE:
    from jobwatch.resolution.postgres import generate_candidates,assess_pair,reconcile,load_records,ResolutionStore
    from jobwatch.resolution import runtime,matching
    from jobwatch.analysis import postgres as analysis_pg
    from test_publisher import raw
    import httpx,json

TEXT='Graduate software engineer. Build distributed Python systems. '*12


@unittest.skipUnless(AVAILABLE,'Install .[analysis,acquisition]')
class ResolutionIntegrationTests(DatabaseTest):
    def setUp(self):
        super().setUp()
        self.client=Collector(self.target.config('jobwatch_collector'),actor='collector:m4-test')

    @unittest.skipUnless(importlib.util.find_spec("sklearn"), "Install .[resolution-index]")
    def test_word_policy_is_a_separate_shadow_artifact(self):
        _, a, _ = self.seed(native_id="1", description=TEXT)
        _, b, _ = self.seed(native_id="2", description=TEXT)
        _, old = generate_candidates(self.client, a, [b])
        result, fresh = generate_candidates(self.client, a, [b], block_policy=matching.WORD_POLICY)
        self.assertNotEqual(old[-1]["id"], fresh[-1]["id"])
        self.assertEqual(result["selected"][0]["version"], str(b))
        _, replay = generate_candidates(self.client, a, [b], block_policy=matching.WORD_POLICY)
        self.assertEqual(replay[-1]["outcome"], "reused")

    def test_candidate_population_and_independent_pair_reuse(self):
        _,a,_=self.seed(native_id='1',description=TEXT)
        _,b,_=self.seed(native_id='2',description=TEXT)
        result,first=generate_candidates(self.client,a,[b])
        self.assertEqual(result['selected'][0]['version'],str(b))
        result,pair=assess_pair(self.client,a,b,'opportunity')
        self.assertEqual(result['verdict'],'unresolved')
        _,c,_=self.seed(native_id='3',description='Similar')
        _,next_gen=generate_candidates(self.client,a,[b,c])
        self.assertNotEqual(first[-1]['id'],next_gen[-1]['id'])
        _,again=assess_pair(self.client,b,a,'opportunity')
        self.assertEqual(again[-1]['id'],pair[-1]['id'])
        self.assertEqual(again[-1]['outcome'],'reused')
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifact_population'),3)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifacts WHERE comparison_version IS NOT NULL'),1)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.document_versions'),0)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.assertions'),0)

    def test_hybrid_and_reconciliation_are_shadow_and_replayable(self):
        _,a,_=self.seed(native_id='1',description=TEXT)
        _,b,_=self.seed(native_id='2',description=TEXT)
        config={'model':'fixture-jev','replicate':'1'}
        q,_=assess_pair(self.client,a,b,'opportunity',target='jev_question',model_config=config)
        receipt={'status':'ok','request_digest':digest(q),'model':'fixture-jev','scores':{'same':.98,'different':.01}}
        result,events=assess_pair(self.client,a,b,'opportunity',target='hybrid_assessment',model_config=config,response_receipt=receipt)
        self.assertEqual(result['verdict'],'same')
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifact_inputs'),2)
        aid=events[-1]['id']
        group,_=reconcile(self.client,a,[aid],'opportunity')
        self.assertEqual(group['status'],'supported_shadow_group')
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.analysis_artifact_inputs'),3)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.recruitment_opportunities'),0)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.identity_claims'),0)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.postings WHERE status='listed'"),2)

    def test_actual_m3_timing_edges_both_sides_and_veto(self):
        with self.target.connect('jobwatch_owner') as conn,conn.transaction():
            actor(conn)
            conn.execute("""UPDATE jobwatch.sources SET status='monitored',validation_url='https://example.org',
            endpoint_checked_at=now(),mapping_verified_at=now(),mapping_verified_by='test',
            mapping_evidence='official page' WHERE id=%s""",(self.source,))
        def capture(year,tag):
            content='<h2>Key dates</h2><p>Start date: June '+str(year)+'</p>'
            body=json.dumps({'jobs':[raw(description=content)],'meta':{'total':1}}).encode()
            transport=httpx.MockTransport(lambda _:httpx.Response(200,headers={'content-type':'application/json','etag':tag},stream=httpx.ByteStream(body)))
            self.assertEqual(self.client.collect_source_captured(self.source,transport=transport)[1],'published')
            vid=self.scalar('SELECT current_version_id FROM jobwatch.postings')
            result=analysis_pg.analyse_version(self.client,vid,outputs=('timing',))
            self.assertFalse(result['failures'])
            aid=next(e['id'] for e in result['executions'] if e['node']=='timing')
            return vid,aid
        a,aa=capture(2027,'"v1"')
        b,bb=capture(2028,'"v2"')
        result,events=assess_pair(self.client,a,b,'opportunity',timing_artifacts={str(a):aa,str(b):bb})
        self.assertEqual(result['verdict'],'unresolved')
        self.assertTrue(result['veto_same'])
        with self.target.connect() as conn:
            edges={r['upstream_artifact'] for r in conn.execute('SELECT upstream_artifact FROM jobwatch.analysis_artifact_inputs WHERE artifact_id=%s',(events[-1]['id'],))}
        self.assertEqual(edges,{aa,bb})

    def test_scope_permissions_and_noncanonical_pairs(self):
        import psycopg
        _,a,_=self.seed(native_id='1',description=TEXT)
        _,b,_=self.seed(native_id='2',description=TEXT)
        _,events=assess_pair(self.client,a,b,'opportunity')
        aid=events[-1]['id']
        self.rejected(psycopg.errors.CheckViolation,'UPDATE jobwatch.analysis_artifacts SET comparison_version=listing_version WHERE artifact_id=%s',params=(aid,))
        self.rejected(psycopg.errors.InsufficientPrivilege,'DELETE FROM jobwatch.analysis_artifact_population',user='jobwatch_collector')
        self.rejected(psycopg.errors.InsufficientPrivilege,'UPDATE jobwatch.analysis_artifacts SET comparison_version=NULL',user='jobwatch_collector')
        self.assertTrue(self.scalar('''SELECT NOT EXISTS (SELECT 1 FROM pg_class c
          CROSS JOIN LATERAL aclexplode(c.relacl) a WHERE c.oid='jobwatch.analysis_artifact_population'::regclass
          AND a.grantee=0 AND a.privilege_type='SELECT')'''))
        # Optional chat roles are not necessarily provisioned in focused DB tests.
        self.assertTrue(self.scalar('''SELECT NOT EXISTS (SELECT 1 FROM pg_roles
          WHERE rolname='jobwatch_chat_readonly' AND has_table_privilege(oid,
          'jobwatch.analysis_artifact_population','SELECT'))'''))
