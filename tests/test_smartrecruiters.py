from datetime import datetime, timezone
import copy
import unittest

from jobwatch import smartrecruiters as sr
from jobwatch.analysis.retained import validate_identity, fields
try:
    from jobwatch.analysis.projection import direct
except ImportError:
    direct=None
from jobwatch.postgres.collection import fetch_records, replay_native
from jobwatch.postgres.material import compare

ENTRY = {'provider': 'smartrecruiters', 'board': 'Acme', 'company': 'Acme', 'region': 'global'}
BASE = sr.base_url(ENTRY)


def summary(pid='123'):
    return {'id': pid, 'company': {'identifier': 'Acme'}, 'name': 'Graduate Engineer',
            'releasedDate': '2026-12-01T13:00:00Z', 'ref': 'https://untrusted.example/never-follow'}


def detail(pid='123'):
    return {**summary(pid), 'applyUrl': f'https://jobs.smartrecruiters.com/Acme/{pid}-graduate-engineer',
            'active': True, 'location': {'city':'Manchester','country':'GB'},
            'jobAd': {'sections': {'jobDescription': {'title':'The role','text':'<p>Build software.</p>'},
                                   'qualifications': {'title':'Requirements','text':'<p>Computer Science degree.</p>'}}}}


class SmartRecruitersTests(unittest.TestCase):
    def test_pagination_detail_replay_analysis_and_positive_only(self):
        calls = []
        def get(url):
            calls.append(url)
            if 'offset=0' in url:
                return {'limit':1, 'offset':0, 'totalFound':2, 'content':[summary()]}
            if 'offset=1' in url:
                return {'limit':1, 'offset':1, 'totalFound':2, 'content':[summary('124')]}
            return detail(url.rsplit('/',1)[-1])
        rows, _, stats, count, absence = fetch_records(ENTRY, get_json=get, pause=lambda _:None,
                                                     clock=lambda:datetime.now(timezone.utc))
        self.assertEqual(count, 4)
        self.assertFalse(absence)
        self.assertEqual(stats['source_records'], 2)
        self.assertEqual(calls, [f'{BASE}?limit=50&offset=0', f'{BASE}?limit=50&offset=1',
                                 f'{BASE}/123',f'{BASE}/124'])
        row = rows[0]
        self.assertEqual(row.key, 'smartrecruiters:acme:123')
        self.assertEqual(replay_native(ENTRY,row.raw),row)
        validate_identity(row.raw,provider='smartrecruiters',origin='collector',board='Acme',native_id='123')
        fields_selected = fields(row.raw,'smartrecruiters','collector')
        self.assertIn(('/detail/jobAd/sections/qualifications/text','html'),fields_selected)
        changed = copy.deepcopy(row.raw)
        changed['detail']['jobAd']['sections']['qualifications']['text'] = 'A different degree.'
        events,_ = compare('smartrecruiters',row.raw,changed,sr.REQUEST_VERSION,sr.REQUEST_VERSION)
        self.assertIn('qualifications.text',events)

    @unittest.skipUnless(direct,'Install .[analysis] for retained HTML projection')
    def test_retained_analysis_projection(self):
        def get(url):
            if 'offset=0' in url:
                return {'limit':1,'offset':0,'totalFound':1,'content':[summary()]}
            return detail()
        rows,_,_,_,_=fetch_records(ENTRY,get_json=get,pause=lambda _:None,
                                   clock=lambda:datetime.now(timezone.utc))
        raw=rows[0].raw
        fields_selected=fields(raw,'smartrecruiters','collector')
        self.assertTrue(direct({'record':raw,'source_fields':fields_selected,'provider':'smartrecruiters',
                                'retained_document':'x'})['fields'])

    def test_pagination_fails_closed(self):
        for bad in ({'limit':50,'offset':0,'totalFound':501,'content':[]},
                    {'limit':50,'offset':1,'totalFound':1,'content':[summary()]},
                    {'limit':50,'offset':0,'totalFound':2,'content':[summary()]},
                    {'limit':50,'offset':0,'totalFound':2,'content':[summary(),summary()]}):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    sr.collect_smartrecruiters(ENTRY,get_json=lambda _:bad,pause=lambda _:None)

    def test_wrong_company_detail_and_application_scope(self):
        for bad in ({**detail(), 'id':'999'},
                    {**detail(), 'company':{'identifier':'Other'}},
                    {**detail(), 'applyUrl':'https://jobs.smartrecruiters.com/Other/123-x'},
                    {**detail(), 'applyUrl':'https://jobs.smartrecruiters.com/Acme/456-x'},
                    {**detail(), 'active':False}):
            with self.assertRaises(ValueError):
                sr.smartrecruiters_posting(ENTRY, {'summary':summary(),'detail':bad})
