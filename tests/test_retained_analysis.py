"""Actual retained-document replay and standard metrics, no DB/network."""
import copy
import importlib.util
import unittest

AVAILABLE=all(importlib.util.find_spec(x) for x in ('hamilton','cassis','bs4','yaml'))
if AVAILABLE:
    from jobwatch.analysis import projection,runtime
    from jobwatch.analysis.common import AnalysisError,bytes_digest
    from jobwatch.analysis.retained import at,source_from_row
    from jobwatch.analysis.evaluation import evaluate_record,extraction_summary,rank_metrics,MemoryArtifacts
    from jobwatch.postgres.evidence import encode_evidence


def row(provider,raw,origin='collector',board='test',native_id='7'):
    evidence=encode_evidence(raw)
    return dict(id='sample-'+provider,provider=provider,origin=origin,board=board,
                native_id=native_id,evidence=evidence,evidence_sha256=bytes_digest(evidence))


@unittest.skipUnless(AVAILABLE,'Install .[analysis]')
class RetainedTests(unittest.TestCase):
    def test_native_provider_paths_and_actual_graph(self):
        text='Application deadline: 29 November 2027'
        cases=[
            (row('greenhouse',{'id':7,'content':f'<p>{text}</p>'}),'/content'),
            (row('ashby',{'jobUrl':'https://jobs.ashbyhq.com/test/7','descriptionHtml':f'<p>{text}</p>'}),'/descriptionHtml'),
            (row('lever',{'id':'7','descriptionPlain':'Intro','lists':[{'text':'Key dates','content':f'<li>{text}</li>'}]}),'/lists/0/content'),
            (row('workable',{'shortcode':'7','description':f'<p>{text}</p>'}),'/description'),
            (row('workday',{'job_url':'https://example.wd1.myworkdayjobs.com/Careers/job/Test/Graduate_7',
                  'sitemap_url':'https://example.wd1.myworkdayjobs.com/Careers/siteMap.xml',
                  'json_ld':{'description':f'<p>{text}</p>'}},board='example.wd1.Careers'),'/json_ld/description')
        ]
        for r,path in cases:
            with self.subTest(provider=r['provider']):
                src=source_from_row(r)
                projected=projection.project(src)
                self.assertTrue(all(at(src['record'],b['field_path']) is not None for b in projected['blocks']))
                store=MemoryArtifacts()
                result=runtime.run(store,src)
                self.assertEqual(result['failures'],{})
                candidate=result['results']['timing']['candidates'][0]
                self.assertFalse(candidate['review_reasons'])
                self.assertEqual(candidate['detail']['normalised_value'],'2027-11-29')
                self.assertEqual(next(e for e in candidate['evidence'] if e['role']=='target')['field_path'],path)
                self.assertFalse(any(e['outcome']=='executed' for e in runtime.run(store,src)['executions']))

    def test_legacy_description_reference_not_other_versions(self):
        text='Required: 2:1'
        sha=bytes_digest(text.encode())
        other=bytes_digest(b'Application deadline: 30 November 2027')
        raw={'legacy_row':{'provider':'greenhouse','board':'test','external_id':'7','description_sha256':sha},
             'descriptions':{sha:{'text':text,'available':True},
                      other:{'text':'Application deadline: 30 November 2027','available':True}}}
        result=evaluate_record(row('greenhouse',raw,'legacy_index'))
        self.assertEqual(result['families']['qualification']['published'][0]['detail']['classification_code'],'UK_2_1')
        self.assertFalse(result['families']['timing']['published'])
        self.assertEqual(result['families']['qualification']['published'][0]['evidence'][0]['field_path'],
                         '/descriptions/'+sha+'/text')
        raw['descriptions'][sha]['available']=False
        self.assertEqual(projection.project(source_from_row(row('greenhouse',raw,'legacy_index')))['status'],'missing_content')
        raw['descriptions'][sha]={'text':'tampered','available':True}
        with self.assertRaisesRegex(AnalysisError,'legacy_description_digest_mismatch'):
            source_from_row(row('greenhouse',raw,'legacy_index'))

    def test_plain_not_parsed_as_html_and_no_heading_leak(self):
        r=row('lever',{'id':'7','descriptionPlain':'C++ vector<int>',
            'lists':[{'text':'Placement only','content':'<p>Application deadline: 29 November 2027</p>'}],
            'additionalPlain':'Application deadline: 29 November 2027'})
        src=source_from_row(r)
        p=projection.project(src)
        self.assertIn('vector<int>',p['text'])
        self.assertEqual(p['blocks'][-1]['headings'],[])
        result=runtime.run(MemoryArtifacts(),src)
        self.assertEqual(len(result['results']['timing']['candidates']),2)
        self.assertTrue(result['results']['timing']['candidates'][0]['review_reasons'])
        self.assertFalse(result['results']['timing']['candidates'][1]['review_reasons'])

    def test_bad_source_identity_and_checksum(self):
        r=row('greenhouse',{'id':'wrong','content':'Required: 2:1'})
        with self.assertRaisesRegex(AnalysisError,'identity_mismatch'):
            source_from_row(r)
        r['evidence_sha256']='0'*64
        with self.assertRaisesRegex(AnalysisError,'digest_mismatch'):
            source_from_row(r)

    def test_label_scope_and_rank_metrics(self):
        a=evaluate_record(row('greenhouse',{'id':7,'content':'Required: 2:1'}))
        gold={'version_id':a['version_id'],'evidence_sha256':a['evidence_sha256'],
             'families':{'qualification':[['required','UK_2_1']]}}
        x=extraction_summary([a],[gold])
        self.assertEqual(x['qualification']['precision'],1)
        self.assertEqual(x['qualification']['recall'],1)
        self.assertIsNone(x['timing']['precision'])
        with self.assertRaises(ValueError):
            extraction_summary([a],[{**gold,'evidence_sha256':'other'}])
        q={'a':2,'b':1,'c':0}
        self.assertEqual(rank_metrics(['a','b'],q,2)['ndcg'],1)
        self.assertEqual(rank_metrics(['a'],q,1)['pooled_recall'],0.5)
        self.assertIsNone(rank_metrics(['a','unknown'],q,2)['ndcg'])
        self.assertEqual(rank_metrics(['a','unknown'],q,2)['judged'],1)

    def test_retrieval_pool_keeps_existing_methods_and_frozen_qrels(self):
        from contextlib import nullcontext
        from unittest.mock import Mock,patch
        from jobwatch.postgres import retrieval_evaluation as ev
        conn=Mock()
        conn.transaction.return_value=nullcontext()
        version={'version_id':'a','posting_key':'test:a','evidence_sha256':'constant'}
        coverage={'embedded_versions':0,'available':True}
        with patch.object(ev.research,'embedding_coverage',return_value=coverage), patch.object(
                  ev.research,'search',return_value={'items':[version]}) as search:
            result=ev.capture_pool(conn,{'task_id':'q1','query':'graduate engineer','history':False,
                                       'include_not_seen':True})
        self.assertEqual([x.kwargs['method'] for x in search.call_args_list],['fts','fts_symbol','bm25_prefiltered','bm25'])
        self.assertEqual(set(result['unavailable']),{'vector','hybrid'})
        self.assertEqual(len(result['judgement_pool']),1)
        self.assertEqual(ev.score_pool(result,[{**result['judgement_pool'][0],'grade':2}])['fts']['ndcg'],1)
        with self.assertRaises(ValueError):
            ev.score_pool(result,[{**result['judgement_pool'][0],'evidence_sha256':'different','grade':1}])
