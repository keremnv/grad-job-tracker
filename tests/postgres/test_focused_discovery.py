"""Disposable qualification of actual M6c writer; no real network/model usage."""
from dataclasses import asdict
import json

import psycopg

from support import DatabaseTest, actor
from jobwatch.discovery.focused import Crawler, Plan
from jobwatch.postgres.focused_discovery import Store,candidate_sources,register_crawl_candidate
from jobwatch.postgres.source_registration import route_registration
from jobwatch.postgres.employer_registration import review_registration
from jobwatch.postgres.acquisition_http import Response


class Transport:
    def __init__(self,pages):self.pages=pages;self.called=[]
    def fetch(self,url,*,byte_limit,deadline):
        self.called.append(url)
        return self.pages[url]


class Scorer:
    model='fixture-jev'
    def score(self,page,links,depth):
        return {'model':self.model,'state':{'page':page.url},'links':[asdict(x) for x in links]},{
            'status':'ok','scores':{f'L{i}_{k}':0.9 for i in range(len(links)) for k in ('target','hub')}}


def response(body,status=200,typ='text/html'):
    return Response(status,{'headers':[('content-type',typ)],'omitted_names':[]},body,True,None)


class FocusedDiscoveryTests(DatabaseTest):
    def test_actual_receipts_evidence_and_candidate_only_boundary(self):
        root='https://example.org/'
        with self.target.connect('jobwatch_owner') as conn,conn.transaction():
            actor(conn)
            conn.execute('UPDATE jobwatch.employers SET careers_url=%s WHERE id=%s',(root,self.employer))
        pages={root+'robots.txt':response(b'User-agent: *\nDisallow:',typ='text/plain'),
               root:response(b'<a href="/careers">Early careers</a>'),
               root+'careers':response(b'<a href="https://jobs.smartrecruiters.com/Test">Apply</a>'
                    b'<script type="application/ld+json">{"@type":"JobPosting","title":"Graduate"}</script>')}
        transport=Transport(pages)
        plan=Plan(self.employer,root,('example.org',),request_limit=3)
        clock=[100.]
        def sleep(d):clock[0]+=d
        with self.target.connect('jobwatch_collector') as conn:
            store=Store(conn,actor='fixture:focused')
            result=Crawler(plan,store,transport,Scorer(),clock=lambda:clock[0],sleep=sleep).run()
            candidates=candidate_sources(conn,store.rid)
            self.assertEqual(len(candidates),2)
            self.assertEqual(result['requests'],3)
            ats=next(c for c in candidates if c['board_address'])
            self.assertEqual(ats['board_address']['provider'],'smartrecruiters')
            self.assertEqual(ats['exact_quote'],'<a href="https://jobs.smartrecruiters.com/Test">')
            self.assertEqual(transport.called,[root+'robots.txt',root,root+'careers'])
            run=conn.execute('SELECT * FROM jobwatch.acquisition_runs WHERE acquisition_run_id=%s',(store.rid,)).fetchone()
            self.assertEqual((run['status'],run['publication_status']),('completed','not_published'))
            coverage=conn.execute('SELECT * FROM jobwatch.coverage_assessments WHERE run=%s',(store.rid,)).fetchone()
            self.assertFalse(coverage['absence_safe'])
            self.assertEqual(coverage['enumeration'],'not_applicable')
            scored=conn.execute("SELECT * FROM jobwatch.acquisition_decisions WHERE within_run=%s AND outcome='deferred'",(store.rid,)).fetchone()
            self.assertEqual(json.loads(scored['policy_parameters'])['receipt']['status'],'ok')
            self.assertIsNone(scored['selection_probability'])
            rid,inserted=register_crawl_candidate(conn,ats['discovery_outcome_id'],actor='fixture:handoff')
            self.assertTrue(inserted)
            self.assertEqual(register_crawl_candidate(conn,ats['discovery_outcome_id'],actor='fixture:handoff'),(rid,False))
            self.assertEqual(route_registration(conn,rid),{'status':'review_required'})
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM jobwatch.document_derivations").fetchone()['n'],1)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM jobwatch.execution_input_documents").fetchone()['n'],1)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.fetch_attempts'),3)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.coverage_evidence_attempts'),3)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.coverage_evidence_captures'),3)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.link_occurrences'),2)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.discovered_boards'),0)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.sources'),1)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.postings'),0)
        with self.target.connect('jobwatch_owner') as conn:
            review_registration(conn,rid,employer_id=self.employer,status='accepted',
                                reason='Synthetic review',actor='fixture:owner',expected_review_id=None)
        with self.target.connect('jobwatch_collector') as conn:
            self.assertEqual(route_registration(conn,rid)['status'],'routed')
            self.assertEqual(route_registration(conn,rid)['status'],'reused')
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.discovered_boards'),1)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.sources'),1)
        self.rejected(psycopg.errors.InsufficientPrivilege,'DELETE FROM jobwatch.discovery_outcomes',user='jobwatch_collector')
        self.rejected(psycopg.errors.InsufficientPrivilege,'UPDATE jobwatch.acquisition_decisions SET reason=\'changed\'',user='jobwatch_collector')

    def test_no_crawl_for_unregistered_careers_host(self):
        plan=Plan(self.employer,'https://example.org/',('example.org',),request_limit=1)
        with self.target.connect('jobwatch_collector') as conn:
            with self.assertRaisesRegex(ValueError,'reviewed employer careers host'):
                Store(conn,actor='fixture:focused').start(plan,'fixture-jev')
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.acquisition_runs'),0)
