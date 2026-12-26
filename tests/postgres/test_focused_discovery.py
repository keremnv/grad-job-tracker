"""Disposable qualification of actual M6c writer; no real network/model usage."""
from dataclasses import asdict
import json

import psycopg

from support import DatabaseTest, actor
from jobwatch.discovery.focused import Crawler, Plan
from jobwatch.postgres.focused_discovery import (Store,board_evidence,candidate_sources,discovery_plan,listed_boards,other_destinations,
    record_board_evidence,register_crawl_candidate,run_focused)
from jobwatch.postgres.source_registration import resolve_board_employer,route_registration
from jobwatch.postgres.employer_registration import register_candidate,review_registration
from jobwatch.discovery.employer_seeds import candidate_from_row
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
               root+'careers':response(('\ufeff<h1>Early careers – UK</h1>\n<a href="https://jobs.smartrecruiters.com/Test">Apply</a>\n'
                    '<script type="application/ld+json">\n{"@type":"JobPosting","title":"Graduate"}\n</script>').encode('utf-8'))}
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
            native_outcome=next(c['discovery_outcome_id'] for c in candidates if not c['board_address'])
            self.assertEqual(ats['board_address']['provider'],'smartrecruiters')
            self.assertEqual(ats['exact_quote'],'<a href="https://jobs.smartrecruiters.com/Test">')
            self.assertEqual(transport.called,[root+'robots.txt',root,root+'careers'])
            locators=conn.execute("""SELECT l.*,p.stored_bytes FROM jobwatch.evidence_locators l
                JOIN jobwatch.document_versions d ON d.document_version_id=l.document
                JOIN jobwatch.captured_representations cap ON cap.captured_representation_id=d.origin_capture
                JOIN jobwatch.payloads p ON p.sha256=d.payload
                WHERE cap.run=%s ORDER BY l.path_scheme,l.start_offset""",(store.rid,)).fetchall()
            self.assertEqual(len(locators),3)
            self.assertEqual({l['path_scheme'] for l in locators},{'html_anchor_ordinal','html_jsonld_script'})
            for loc in locators:
                text=bytes(loc['stored_bytes']).decode('utf-8-sig')
                self.assertEqual(loc['offset_unit'],'unicode_codepoint')
                self.assertIsNone(loc['source_locator'])  # direct source, not a derived locator
                self.assertEqual(text[loc['start_offset']:loc['end_offset']],loc['exact_quote'])
            native=next(l for l in locators if l['path_scheme']=='html_jsonld_script')
            self.assertEqual(native['field_path'],'3:0')
            self.assertEqual(json.loads(native['exact_quote'])['@type'],'JobPosting')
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
            lineage=conn.execute("""SELECT d.derived_from_document_version_id AS parent_document,
                       i.input_documents_document_version_id AS document
                FROM jobwatch.employer_registrations r
                JOIN jobwatch.document_derivations d ON d.document_version_id=r.projection
                JOIN jobwatch.execution_input_documents i ON i.execution_id=r.produced_by
                WHERE r.registration_id=%s""",(rid,)).fetchone()
            self.assertEqual(lineage['parent_document'],ats['document_version_id'])
            self.assertEqual(lineage['document'],ats['document_version_id'])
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

    def test_embedded_board_and_own_job_list_are_exact_evidence(self):
        root='https://example.org/'
        with self.target.connect('jobwatch_owner') as conn,conn.transaction():
            actor(conn)
            conn.execute('UPDATE jobwatch.employers SET careers_url=%s WHERE id=%s',(root,self.employer))
        tag='<script src="https://boards.eu.greenhouse.io/embed/job_board/js?for=example">'
        body=('<h1>Café roles</h1>'+''.join(f'<a href="/roles/{n}">Data Analyst</a>' for n in 'abc')+tag+'</script>').encode()
        transport=Transport({root+'robots.txt':response(b'',status=404),root:response(body)})
        with self.target.connect('jobwatch_collector') as conn:
            store=Store(conn,actor='fixture:focused')
            Crawler(Plan(self.employer,root,('example.org',),request_limit=2),store,transport,Scorer(),sleep=lambda _:None).run()
            found={c['source_kind']:c for c in candidate_sources(conn,store.rid)}
            self.assertEqual(set(found),{'ats_board','own_job_list'})
            self.assertEqual((found['ats_board']['exact_quote'],found['ats_board']['path_scheme']),(tag,'html_embed_script'))
            self.assertEqual((found['own_job_list']['uri'],found['own_job_list']['exact_quote']),(root,'<a href="/roles/a">'))
            for loc in conn.execute("""SELECT l.*,p.stored_bytes FROM jobwatch.evidence_locators l JOIN jobwatch.document_versions d
                    ON d.document_version_id=l.document JOIN jobwatch.payloads p ON p.sha256=d.payload""").fetchall():
                self.assertEqual(bytes(loc['stored_bytes']).decode()[loc['start_offset']:loc['end_offset']],loc['exact_quote'])
            rid,_=register_crawl_candidate(conn,found['ats_board']['discovery_outcome_id'],actor='fixture:handoff')
            self.assertEqual(route_registration(conn,rid),{'status':'review_required'})
            with self.assertRaises(ValueError):
                register_crawl_candidate(conn,found['own_job_list']['discovery_outcome_id'],actor='fixture:handoff')

    def test_script_built_board_and_other_destinations_from_stored_links(self):
        root='https://example.org/'
        with self.target.connect('jobwatch_owner') as conn,conn.transaction():
            actor(conn)
            conn.execute('UPDATE jobwatch.employers SET careers_url=%s WHERE id=%s',(root,self.employer))
        feed='<link rel="alternate" type="application/rss+xml" href="/jobs.rss">'
        body=(feed+'<h1>Café</h1><a href="https://x.teamtailor.com/jobs">Jobs</a><a href="https://x-careers.example.net/">Careers</a><a href="https://news.example.net/">News</a>'
              "<script>const BOARD = 'example'; fetch('https://api.ashbyhq.com/posting-api/job-board/' + BOARD)</script>").encode()
        transport=Transport({root+'robots.txt':response(b'',status=404),root:response(body)})
        with self.target.connect('jobwatch_collector') as conn:
            store=Store(conn,actor='fixture:focused')
            Crawler(Plan(self.employer,root,('example.org',),request_limit=4),store,transport,Scorer(),sleep=lambda _:None).run()
            self.assertEqual(transport.called,[root+'robots.txt',root])
            found=candidate_sources(conn,store.rid)
            self.assertEqual([(c['source_kind'],c['path_scheme'],c['exact_quote']) for c in found],[('ats_board','html_embed_constant',"BOARD = 'example'")])
            away=other_destinations(conn,store.rid)
            self.assertEqual([(r['kind'],r['system'],r['host'],r['pages']) for r in away],
                             [('feed','teamtailor','example.org',1),('job_system','teamtailor','x.teamtailor.com',1),('other_site',None,'x-careers.example.net',1)])
            self.assertEqual((away[0]['exact_quote'],away[0]['first_page']),(feed,root))
            for loc in conn.execute("""SELECT l.*,p.stored_bytes FROM jobwatch.evidence_locators l JOIN jobwatch.document_versions d
                    ON d.document_version_id=l.document JOIN jobwatch.payloads p ON p.sha256=d.payload""").fetchall():
                self.assertEqual(bytes(loc['stored_bytes']).decode()[loc['start_offset']:loc['end_offset']],loc['exact_quote'])
            rid,_=register_crawl_candidate(conn,found[0]['discovery_outcome_id'],actor='fixture:handoff')
            self.assertEqual(route_registration(conn,rid),{'status':'review_required'})
            with self.assertRaises(ValueError):
                other_destinations(conn,'missing')

    def test_keyword_run_is_the_default_and_its_receipts_say_so(self):
        root='https://example.org/'
        with self.target.connect('jobwatch_owner') as conn,conn.transaction():
            actor(conn)
            conn.execute('UPDATE jobwatch.employers SET careers_url=%s WHERE id=%s',(root,self.employer))
        transport=Transport({root+'robots.txt':response(b'',status=404),root:response(b'<a href="/careers">Careers</a><a href="/international">International</a>'),
                             root+'careers':response(b'<a href="https://jobs.lever.co/example">Jobs</a>')})
        with self.target.connect('jobwatch_collector') as conn:
            r=run_focused(conn,Plan(self.employer,root,('example.org',)),actor='fixture:keywords',transport=transport)
            self.assertEqual((r['requests'],r['reason']),(3,'only_low_scores_left'))
            rows=conn.execute("SELECT reason,policy_parameters p FROM jobwatch.acquisition_decisions WHERE within_run=%s ORDER BY recorded_at",(r['run_id'],)).fetchall()
            self.assertEqual([x['reason'] for x in rows],['keywords_scored_batch','best_first_keywords'])
            self.assertEqual({json.loads(x['p'])['policy'] for x in rows},{'keyword-target-hub-focused-v1'})

    def test_one_run_from_the_local_list_to_a_reviewed_two_way_identity(self):
        root,ashby='https://www.example.org/','https://jobs.ashbyhq.com/'
        with self.target.connect('jobwatch_owner') as conn,conn.transaction():
            actor(conn)
            conn.execute("UPDATE jobwatch.employers SET careers_url=%s,name='Example Group' WHERE id=%s",(root,self.employer))
        def page(site):return response(('{"publicWebsite":"'+site+'"}').encode())
        none=response(b'',status=404)
        transport=Transport({ashby+'robots.txt':none,root+'robots.txt':none,'https://jobs.lever.co/robots.txt':none,
            ashby+'Example-Group':page('http://example.org/about'),ashby+'example':page('https://example.net'),'https://jobs.lever.co/example':none,
            root:response(b'<a href="/careers">Careers</a>'),root+'careers':response(b'<a href="'+ashby.encode()+b'Example-Group">Jobs</a><a href="'+ashby.encode()+b'customer">C</a>'),
            ashby+'customer':page('https://customer.example')})
        with self.target.connect('jobwatch_collector') as conn:
            for n,(provider,slug) in enumerate((('ashby','example'),('ashby','Example-Group'),('lever','example'),('ashby','examples'),('greenhouse','example'))):
                url={'ashby':ashby,'lever':'https://jobs.lever.co/','greenhouse':'https://boards.greenhouse.io/'}[provider]+slug
                register_candidate(conn,candidate_from_row('ats_companies',{'name':slug,'ats':provider,'slug':slug,'url':url},source_uri='https://list.example/',
                    snapshot_sha256='0'*64,row_locator=str(n),observed_at=conn.execute('SELECT clock_timestamp() t').fetchone()['t']),actor='fixture:list')
            self.assertEqual([(a.key,why) for a,why in listed_boards(conn,'Example Group',root)],
                [('ashby:example-group','listed_name'),('ashby:example','listed_name'),('greenhouse:example','listed_name'),('lever:example','listed_name')])
            plan=discovery_plan(conn,self.employer)
            self.assertEqual([url for url,_ in plan.boards],[ashby+'Example-Group',ashby+'example','https://jobs.lever.co/example'])
            self.assertEqual(plan.hosts,('www.example.org','example.org','careers.example.org','jobs.example.org'))
            run=run_focused(conn,plan,actor='fixture:unified',transport=transport)
            self.assertEqual(run['two_way'],['ashby:example-group'])
            self.assertEqual(len(transport.called),len(set(transport.called)))
            found=board_evidence(conn,run['run_id'])
            self.assertEqual({k:(r['evidence'],r['picked_because']) for k,r in found.items()},{'ashby:example-group':('both_ways','listed_name'),
                'ashby:example':('other_site','listed_name'),'lever:example':('not_confirmed','listed_name'),'ashby:customer':('conflict',None)})
            self.assertEqual(found['ashby:example-group']['website_quote'],'http://example.org/about')
            for loc in conn.execute("""SELECT l.*,p.stored_bytes FROM jobwatch.evidence_locators l JOIN jobwatch.document_versions d
                    ON d.document_version_id=l.document JOIN jobwatch.payloads p ON p.sha256=d.payload WHERE l.start_offset IS NOT NULL""").fetchall():
                self.assertEqual(bytes(loc['stored_bytes']).decode()[loc['start_offset']:loc['end_offset']],loc['exact_quote'])
            # The board's own page is enough to register a claim, never to route it.
            outcomes=[c for c in candidate_sources(conn,run['run_id']) if c['path_scheme']=='html_embed_board_website']
            self.assertEqual([c['uri'] for c in outcomes],[ashby+'Example-Group'])
            rid,_=register_crawl_candidate(conn,outcomes[0]['discovery_outcome_id'],actor='fixture:handoff')
            self.assertEqual(conn.execute('SELECT website_hint w FROM jobwatch.employer_registrations WHERE registration_id=%s',(rid,)).fetchone()['w'],'https://example.org/about')
            self.assertEqual(route_registration(conn,rid),{'status':'review_required'})
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.discovered_boards'),0)
        def review(status,expected):
            with self.target.connect('jobwatch_owner') as conn:
                return review_registration(conn,rid,employer_id=self.employer if status=='accepted' else None,status=status,reason='Synthetic',actor='fixture:owner',expected_review_id=expected)
        first=review('accepted',None)
        resolve=lambda conn:resolve_board_employer(conn,conn.execute("SELECT * FROM jobwatch.discovered_boards").fetchone(),'example')
        with self.target.connect('jobwatch_collector') as conn:
            self.assertEqual(route_registration(conn,rid),{'status':'routed','board_key':'ashby:example-group'})
            self.assertEqual(resolve(conn),(None,'independent_identity_required'))
            for key in ('ashby:example','ashby:customer','ashby:unknown'):
                with self.assertRaises(ValueError):record_board_evidence(conn,run['run_id'],key)
            record_board_evidence(conn,run['run_id'],'ashby:example-group')
            row=conn.execute('SELECT * FROM jobwatch.discovered_boards').fetchone()
            self.assertEqual((row['identity_status'],row['official_website'],row['careers_url']),('verified_official_link','https://example.org/about',root+'careers'))
            self.assertEqual(resolve(conn),(self.employer,None))
        review('disputed',first)
        with self.target.connect('jobwatch_collector') as conn:
            self.assertEqual(resolve(conn),(None,'conflicting_registration_reviews'))
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.sources'),1)

    def test_no_crawl_for_unregistered_careers_host(self):
        plan=Plan(self.employer,'https://example.org/',('example.org',),request_limit=1)
        with self.target.connect('jobwatch_collector') as conn:
            with self.assertRaisesRegex(ValueError,'reviewed employer careers host'):
                Store(conn,actor='fixture:focused').start(plan,'fixture-jev')
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.acquisition_runs'),0)
