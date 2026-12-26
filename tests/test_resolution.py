"""Actual Hamilton execution with frozen candidates and mocked Jev transport."""
import importlib.util
import unittest
from unittest.mock import patch

AVAILABLE=all(importlib.util.find_spec(x) for x in ('hamilton','cassis','bs4','yaml','httpx'))
if AVAILABLE:
    from jobwatch.resolution import runtime,matching,evaluation
    from jobwatch.resolution.jev import JevClient
    from jobwatch.analysis.common import AnalysisError,digest
    import httpx
    import json

TEXT='Graduate engineering programme. ' * 20
ROUTE='https://job-boards.greenhouse.io/example/jobs/123'


def record(i,**changes):
    return {**{'version':str(i),'key':'greenhouse:example:'+str(i),'cross_site_key':'','title':'Graduate Software Engineer',
               'company':'Example Engineering','location':'Manchester','url':f'https://example.org/jobs/{i}',
               'application_url':'','description':TEXT,'description_truncated':False,'origin':'collector',
               'evidence_digest':digest(i),'artifacts':[]},**changes}


def model():
    return {'model':'test-jev','replicate':'1'}


def good(q,same=.97,different=.01):
    return {'status':'ok','request_digest':digest(q),'model':q['model'],'scores':{'same':same,'different':different}}


def timing(year):
    value={'candidates':[{'review_reasons':[],'detail':{'kind':'employment_start','normalised_value':str(year)+'-09'}}]}
    return [{'artifact':digest(['timing',year]),'node':'timing','output_digest':digest(value),'value':value}]


@unittest.skipUnless(AVAILABLE,'Install .[analysis,acquisition]')
class ResolutionTests(unittest.TestCase):
    def test_population_changes_invalidate_only_candidates_not_pair(self):
        s=evaluation.MemoryStore()
        a,b,c=record(1),record(2),record(3,title='Other graduate')
        old,e1=runtime.generate(s,a,[b])
        _,p1=runtime.pair(s,a,b,'opportunity')
        _,e2=runtime.generate(s,a,[b,c])
        _,p2=runtime.pair(s,b,a,'opportunity')
        self.assertNotEqual(e1[-1]['id'],e2[-1]['id'])
        self.assertEqual(p1[-1]['id'],p2[-1]['id'])
        self.assertEqual(p2[-1]['outcome'],'reused')
        self.assertEqual(old['selected'][0]['version'],'2')

    def test_candidate_union_without_employer_filter_and_budget_ties(self):
        s=evaluation.MemoryStore()
        rows=[record(i,company='Different') for i in range(2,7)]
        result,_=runtime.generate(s,record(1),rows,block_policy={**matching.BLOCK_POLICY,'max_candidates':2})
        self.assertEqual(len(result['selected']),2)
        self.assertEqual(len(result['budget_excluded']),3)
        self.assertIn('description_fingerprint',result['selected'][0]['reasons'])
        self.assertEqual(result['population_count'],5)
        self.assertNotIn('negative',str(result))

    @unittest.skipUnless(importlib.util.find_spec("sklearn"), "Install .[resolution-index]")
    def test_word_route_preserves_exact_and_ties(self):
        query = record(1)
        rows = [record(i, company="Different") for i in range(2, 7)]
        policy = {**matching.WORD_POLICY, 'max_candidates': 2}
        result, _ = runtime.generate(evaluation.MemoryStore(), query, rows, block_policy=policy)
        self.assertEqual(len(result['budget_excluded']), 3)
        self.assertIn('description_fingerprint', result['selected'][0]['reasons'])
        self.assertEqual(result['selected'][0]['version'], '2')
        empty, _ = runtime.generate(evaluation.MemoryStore(), query, [], block_policy=policy)
        self.assertEqual(empty['selected'], [])

    def test_rules_semantic_relations_and_generic_urls(self):
        a,b=record(1,application_url=ROUTE),record(2,application_url=ROUTE)
        self.assertEqual(matching.rules(a,b,'application_route',matching.RULE_POLICY)['verdict'],'same')
        self.assertEqual(matching.rules(a,b,'opportunity',matching.RULE_POLICY)['verdict'],'same')
        self.assertEqual(matching.rules(a,b,'programme',matching.RULE_POLICY)['verdict'],'unresolved')
        b['application_url']='https://job-boards.greenhouse.io/example/jobs/456'
        self.assertEqual(matching.rules(a,b,'application_route',matching.RULE_POLICY)['verdict'],'different')
        self.assertEqual(matching.rules(a,b,'opportunity',matching.RULE_POLICY)['verdict'],'unresolved')
        a['application_url']=b['application_url']='https://example.org/careers'
        self.assertEqual(matching.rules(a,b,'application_route',matching.RULE_POLICY)['verdict'],'unresolved')

    def test_truncated_prefix_not_fingerprint_equivalence(self):
        a,b=record(1,application_url=ROUTE),record(2,application_url=ROUTE,description_truncated=True)
        self.assertEqual(matching.rules(a,b,'opportunity',matching.RULE_POLICY)['verdict'],'unresolved')

    def test_conflict_veto_and_no_transitive_merge(self):
        s=evaluation.MemoryStore()
        a,b=record(1,artifacts=timing(2027)),record(2,artifacts=timing(2028))
        q,_=runtime.pair(s,a,b,'opportunity',target='jev_question',model_config=model())
        result,events=runtime.pair(s,a,b,'opportunity',target='hybrid_assessment',model_config=model(),response_receipt=good(q))
        self.assertEqual(result['verdict'],'unresolved')
        self.assertTrue(result['veto_same'])
        self.assertEqual(len(s.rows[events[-1]['id']][0]['inputs']),4)
        det=next(m for m,v in s.rows.values() if m['node']=='deterministic_assessment')
        self.assertEqual(det['inputs']['right']['analysis_refs'][0]['artifact'],timing(2028)[0]['artifact'])

    def test_threshold_and_receipt_revision_recompute_only_hybrid(self):
        s=evaluation.MemoryStore()
        a,b=record(1),record(2)
        q,_=runtime.pair(s,a,b,'opportunity',target='jev_question',model_config=model())
        options=dict(target='hybrid_assessment',model_config=model(),response_receipt=good(q))
        result,_=runtime.pair(s,a,b,'opportunity',**options)
        self.assertEqual(result['verdict'],'same')
        result,events=runtime.pair(s,a,b,'opportunity',threshold_policy={**matching.MODEL_POLICY,'accept':.99},**options)
        self.assertEqual(result['verdict'],'unresolved')
        self.assertEqual([e['node'] for e in events if e['outcome']=='executed'],['hybrid_assessment'])

    def test_revised_timing_invalidates_pair_not_candidates(self):
        s=evaluation.MemoryStore()
        a,b=record(1),record(2,artifacts=timing(2027))
        _,old=runtime.generate(s,a,[b])
        _,p1=runtime.pair(s,a,b,'opportunity')
        b['artifacts']=timing(2028)
        _,new=runtime.generate(s,a,[b])
        _,p2=runtime.pair(s,a,b,'opportunity')
        self.assertEqual(old[-1]['id'],new[-1]['id'])
        self.assertNotEqual(p1[-1]['id'],p2[-1]['id'])

    def test_frozen_identical_pairs_and_independent_labels(self):
        a,b,c,d=record(1),record(2),record(3),record(4,title='Unrelated',description='',location='Berlin')
        records=[a,b,c,d]
        frozen=evaluation.freeze(records,['1'],block_policy={**matching.BLOCK_POLICY,'max_candidates':2})
        labels=[{'left':'1','right':'2','relation':'opportunity','label':'same'},
                {'left':'1','right':'3','relation':'opportunity','label':'different'},
                {'left':'1','right':'4','relation':'opportunity','label':'same'}]
        result=evaluation.compare(frozen,records,labels,model_config=model(),receipt_provider=lambda q:good(q))
        self.assertEqual(result['rules']['pairs'],result['hybrid']['pairs'])
        self.assertEqual(result['candidate_recall_on_reference'],.5)
        self.assertEqual(result['hybrid']['precision'],.5)
        self.assertEqual(result['hybrid']['end_to_end_recall_on_reference_positives'],.5)
        self.assertEqual(result['rules']['predicted'],{'unresolved':2})
        self.assertEqual(result['pair_digest'],digest(frozen['pairs']))
        self.assertEqual([r['pair'] for r in result['comparisons']],frozen['pairs'])
        records[1]['title']='Modified'
        with self.assertRaises(AnalysisError):
            evaluation.compare(frozen,records,labels,model_config=model())

    def test_missing_model_remains_unresolved_not_a_negative(self):
        records=[record(1),record(2)]
        frozen=evaluation.freeze(records,['1'])
        result=evaluation.compare(frozen,records,[],model_config=model())
        self.assertEqual(result['model_statuses'],{'not_run':1})
        self.assertIsNone(result['hybrid']['precision'])
        self.assertEqual(result['hybrid']['predicted'],{'unresolved':1})

    def test_jev_dispatch_allowlist_budget_and_invalid_scores(self):
        seen=[]
        def handler(req):
            body=json.loads(req.content)
            seen.append(body)
            self.assertEqual(req.url.path,'/v1/systemone')
            self.assertNotIn('replicate',body)
            self.assertNotIn('version',body['state']['left'])
            return httpx.Response(200,json={'model':'test-jev','answers':{'same':{'type':'noul','noul':0.97},'different':{'type':'noul','noul':0.02}},'usage':{'cost':0.001}})
        client=JevClient(api_key='test',base_url='https://api.typesafe.ai',model='test-jev',max_calls=1,usd_limit=1,usd_per_million=.05,transport=httpx.MockTransport(handler))
        try:
            q=matching.question(record(1),record(2),'opportunity',model())
            self.assertEqual(client.evaluate(q)['status'],'ok')
            self.assertEqual(client.evaluate(q)['status'],'budget_exhausted')
            self.assertEqual(client.calls,1)
            self.assertEqual(len(seen),1)
        finally:
            client.close()
        q=matching.question(record(1),record(2),'opportunity',model())
        with self.assertRaises(AnalysisError):
            matching.hybrid(matching.rules(record(1),record(2),'opportunity',matching.RULE_POLICY),q,good(q,1.1),matching.MODEL_POLICY)

    def test_shadow_reconciliation_refuses_transitive_merge(self):
        def edge(l,r,verdict):
            v={'relation':'opportunity','verdict':verdict}
            return {'left':l,'right':r,'artifact':digest([l,r,verdict]),'output_digest':digest(v),'value':v}
        s=evaluation.MemoryStore()
        a,b=edge('1','2','same'),edge('2','3','same')
        old,events=runtime.reconcile(s,'1',[a,b],'opportunity')
        self.assertEqual(old['status'],'review')
        self.assertEqual(old['unconfirmed_pairs'],[['1','3']])
        conflict,again=runtime.reconcile(s,'1',[a,b,edge('1','3','different')],'opportunity')
        self.assertEqual(conflict['status'],'disputed')
        self.assertNotEqual(events[-1]['id'],again[-1]['id'])
        self.assertEqual(len(s.rows),2)

    def test_review_record_cannot_contain_owner_data(self):
        with self.assertRaises(AnalysisError):
            matching.question(record(1,notes='private'),record(2),'opportunity',model())


if __name__=='__main__':
    unittest.main()
