"""Offline M3; actual Hamilton graph and Cassis XMI, no database or network."""
import copy
import importlib.util
import unittest
from unittest.mock import patch

AVAILABLE=all(importlib.util.find_spec(x) for x in ('hamilton','cassis','bs4','yaml'))
if AVAILABLE:
    from jobwatch.analysis import runtime,contracts,nodes,projection,cas_analysis,mappings
    from jobwatch.analysis.common import digest,AnalysisError
    from hamilton import driver


class MemoryStore:
    def __init__(self):
        self.rows={}
        self.errors=[]
    def lookup(self,meta):
        entry=self.rows.get(meta['id'])
        if entry:
            assert entry[0]==meta
            return copy.deepcopy(entry[1])
        return None
    def save(self,meta,value,kwargs):
        assert meta['id'] not in self.rows
        self.rows[meta['id']]=(copy.deepcopy(meta),copy.deepcopy(value))
        return 'executed'
    def failure(self,meta,reason):
        self.errors.append((meta,reason))


def source(content):
    return {'listing_version':'synthetic-version','retained_document':'doc','capture':'c',
            'member_path':'/jobs/0','record':{'id':'7','title':'Graduate Engineer','updated_at':'2026-12-21',
                                           'content':content}}


CONTROL='<h2>Requirements</h2><p>Required: 2:1</p><h2>Key dates</h2><p>Application deadline: 29th November 2027<br>Start date: June 2028</p>'


@unittest.skipUnless(AVAILABLE,'Install .[analysis] for M3 tests')
class AnalysisTests(unittest.TestCase):
    def executed(self,result):
        self.assertEqual(result['failures'],{})
        return [n['node'] for n in result['executions'] if n['outcome']=='executed']

    def test_actual_graph_and_selective_durable_reuse(self):
        store=MemoryStore()
        first=runtime.run(store,source(CONTROL))
        self.assertEqual(set(self.executed(first)),{'projection','annotated_document','qualification','timing','direct_fields'})
        self.assertEqual(len(store.rows),5)
        self.assertEqual(self.executed(runtime.run(store,source(CONTROL))),[])
        # New driver/adapter, same persisted invocation records. Changes to
        # reference data invalidate qualification alone, not CAS/timing.
        revised=runtime.run(store,source(CONTROL),grade_codes={'2:1':'REVISED_CODE'})
        self.assertEqual(self.executed(revised),['qualification'])
        self.assertEqual(len(store.rows),6)
        self.assertEqual(first['results']['timing'],revised['results']['timing'])
        self.assertEqual(revised['results']['qualification']['candidates'][0]['detail']['classification_code'],'REVISED_CODE')
        q=[m for m,_ in store.rows.values() if m['node']=='qualification']
        self.assertNotEqual(q[0]['id'],q[1]['id'])
        self.assertEqual(q[0]['inputs']['annotated_document'],q[1]['inputs']['annotated_document'])
        self.assertEqual(q[1]['inputs']['grade_codes']['value'],{'2:1':'REVISED_CODE'})

    def test_timing_only_does_not_execute_qualification(self):
        store=MemoryStore()
        result=runtime.run(store,source(CONTROL),outputs=('timing',))
        self.assertEqual(set(self.executed(result)),{'projection','annotated_document','timing'})
        self.assertTrue(all('grade_codes' not in m['inputs'] for m,_ in store.rows.values()))

    def test_source_change_invalidates_descendants(self):
        store=MemoryStore()
        runtime.run(store,source(CONTROL))
        result=runtime.run(store,source(CONTROL.replace('June 2028','July 2028')))
        self.assertEqual(len(self.executed(result)),5)
        self.assertEqual(len(store.rows),10)

    def test_projection_structure_unicode_and_xmi(self):
        value=source('&lt;h2&gt;🎓 Graduate intake&lt;/h2&gt;&lt;p&gt;Application deadline: 29th November 2027&lt;br&gt;Start date: June 2028&lt;/p&gt;')
        p=projection.project(value)
        self.assertTrue(p['escaped_html'])
        self.assertIn('2027\nStart date',p['text'])
        a=cas_analysis.annotate(p)
        restored=cas_analysis.load(a,p)
        self.assertEqual(restored.sofa_string,p['text'])
        result=runtime.run(MemoryStore(),value)
        dates=result['results']['timing']['candidates']
        self.assertEqual(len(dates),2)
        for c in dates:
            for e in c['evidence']:
                self.assertEqual(p['text'][e['start_offset']:e['end_offset']],e['exact_quote'])
        self.assertEqual(dates[1]['detail']['normalised_value'],'2028-06')
        self.assertNotIn('earliest',dates[1]['detail'])
        self.assertEqual(dates[0]['review_reasons'],['unverified_heading_scope'])

    def test_plain_nested_and_repeated_content_survive(self):
        p=projection.project(source('Plain text<div>before<ul><li>same<ul><li>nested</li></ul>after</li><li>same</li></ul>end</div><a href="/x">anchor</a>'))
        self.assertEqual(p['text'].count('same'),2)
        for word in ('Plain text','before','nested','after','end','anchor'):
            self.assertIn(word,p['text'])
        self.assertEqual(p['links'][0]['href'],'/x')
        self.assertEqual([x['ordinal'] for x in p['blocks']],list(range(len(p['blocks']))))

    def test_scope_conflicts_and_unresolved_alternative(self):
        value=source('<h2>Placement only</h2><p>Application deadline: 25 January 2027</p>'
                     '<h2>Graduate intake</h2><p>Application deadline: 26 January 2027</p>'
                     '<h2>Qualifications</h2><p>Required: 2:1 or 2:2 with experience</p>'
                     '<p>Required: 2:1</p><p>Preferred: 2:1</p>')
        result=runtime.run(MemoryStore(),value)['results']
        q=result['qualification']
        self.assertEqual(len(q['unresolved']),2)
        self.assertEqual(len(q['candidates']),2)
        self.assertTrue(all('competing_readings' in c['review_reasons'] for c in q['candidates']))
        self.assertTrue(all(c['review_reasons'] for c in result['timing']['candidates']))
        self.assertIn('unverified_heading_scope',result['timing']['candidates'][0]['review_reasons'])

    def test_adjacent_alternative_blocks_review(self):
        q=runtime.run(MemoryStore(),source('<h2>Requirements</h2><p>Required: 2:1</p><p>Or equivalent experience</p>'))['results']['qualification']
        self.assertEqual(q['candidates'][0]['review_reasons'],['possible_alternative'])
        self.assertTrue(any(x['role']=='context' for x in q['candidates'][0]['evidence']))

    def test_bad_dates_and_missing_content_are_not_negative_facts(self):
        result=runtime.run(MemoryStore(),source('<p>Application deadline: 31 February 2027</p>'))['results']
        self.assertEqual(result['timing']['candidates'],[])
        self.assertEqual(len(result['timing']['unresolved']),1)
        result=runtime.run(MemoryStore(),source(None))['results']
        self.assertEqual(result['qualification']['status'],'missing_content')
        self.assertEqual(result['timing']['candidates'],[])
        self.assertEqual(result['direct_fields']['candidates'],[])

    def test_contract_mutation_fails_closed(self):
        graph=driver.Builder().with_modules(nodes).build()
        model=contracts.ontology()
        model=copy.deepcopy(model)
        claim=next(x for x in model['concepts'] if x['name']=='TimingClaim')
        claim['requires'].append('TimingClaim.earliest')
        with self.assertRaises(AnalysisError):contracts.validate(graph,model)
        ts=cas_analysis.typesystem()
        ts.get_type('gjw.Mention').get_feature('value').rangeType=ts.get_type('uima.cas.Integer')
        with self.assertRaises(AnalysisError):contracts.validate(graph,ts=ts)

    def test_independent_branch_failure_and_resume(self):
        class BrokenStore(MemoryStore):
            broken=True
            def save(self,meta,value,kwargs):
                if self.broken and meta['node']=='qualification':
                    raise AnalysisError('injected')
                return super().save(meta,value,kwargs)
        store=BrokenStore()
        first=runtime.run(store,source(CONTROL))
        self.assertEqual(first['failures'],{'qualification':'analysis_failed'})
        self.assertIn('timing',first['results'])
        self.assertEqual(len(store.errors),1)
        store.broken=False
        self.assertEqual(self.executed(runtime.run(store,source(CONTROL))),['qualification'])

    def test_uncertain_output_commit_reconciles_existing_result(self):
        class LostAck(MemoryStore):
            def save(self,meta,value,kwargs):
                super().save(meta,value,kwargs)
                if meta['node']=='qualification':
                    raise RuntimeError('lost ack')
                return 'executed'
        store=LostAck()
        result=runtime.run(store,source(CONTROL))
        self.assertEqual(result['failures'],{})
        self.assertEqual(len(store.rows),5)
        self.assertEqual(len(store.errors),0)
        self.assertIn('reconciled',[e['outcome'] for e in result['executions']])

    def test_no_hard_cutoff_or_open_claim_from_midnight_or_update(self):
        value=source('<p>Application deadline: Midnight, 29th November 2027</p>')
        out=runtime.run(MemoryStore(),value)['results']
        claim=out['timing']['candidates'][0]['detail']
        self.assertEqual(claim['kind'],'closes')
        self.assertEqual(claim['earliest'],'2027-11-29')
        self.assertNotIn('instant',claim)
        self.assertEqual(out['direct_fields']['candidates'],[])
        self.assertIn('updated_at',[x['field_path'][1:] for x in out['direct_fields']['fields']])


if __name__=='__main__':
    unittest.main()
