from dataclasses import replace
import http.server
import json
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest

try:
    import httpx
except ImportError:
    httpx=None

from jobwatch.discovery.focused import Crawler, KeywordScorer, Plan, JevScorer, ats, html_page, job_list
from jobwatch.discovery.focused_http import PublicTransport, resolve_public, url_identity
from jobwatch.postgres.acquisition_http import CaptureError, Response
from jobwatch.resolution.jev import JevClient

ROOT='https://example.org/'
ROBOTS=ROOT+'robots.txt'
CAREERS=ROOT+'careers'
GRAD=ROOT+'graduate'
ABOUT=ROOT+'about'
BOARD='https://job-boards.greenhouse.io/test'
NATIVE=b'<script type="application/ld+json">{"@type":"JobPosting","title":"Graduate Software Engineer"}</script>'


def response(body,typ='text/html',status=200,redirect=None):
    if isinstance(body,str):
        body=body.encode()
    return Response(status,{'headers':[('content-type',typ)],'omitted_names':[],
                      **({'redirect':redirect} if redirect else {})},body,True,None)


class FakeClock:
    def __init__(self):self.t=100
    def __call__(self):return self.t
    def sleep(self,n):self.t+=n


class Transport:
    def __init__(self,pages):
        self.pages=pages
        self.calls=[]
    def fetch(self,url,*,byte_limit,deadline):
        self.calls.append(url)
        r=self.pages[url]
        if r.nbytes>byte_limit:
            return replace(r,body=r.body[:byte_limit],complete=False,reason='byte_limit',received_bytes=r.nbytes)
        return r


class Recorder:
    def __init__(self):
        self.events=[]
        self.candidates=[]
        self.lists=[]
        self.pages=[]
        self.selected=[]
        self.batches=[]
        self.final=None
    def start(self,p,model):self.events.append(('start',model))
    def reserve(self,url,purpose,decision,parent):
        self.events.append(('reserve',url,purpose,decision,parent))
        return str(len(self.events))
    def record(self,attempt,url,result):
        self.events.append(('record',url,attempt,result.status))
        return 'capture-'+attempt
    def document(self,url,capture,response,page,decision):
        self.pages.append((url,page))
        return [url+'#'+str(l.ordinal) for l in page.links]
    def candidate(self,lid,address,decision):self.candidates.append((lid,address.key))
    def job_list(self,lid,decision):self.lists.append(lid)
    def board_page(self,lid,address,decision):self.candidates.append((lid,'page of '+address.key))
    def scores(self,ids,request,receipt,depth):
        self.batches.append((ids,request,receipt))
        return ids
    def select(self,ref,others,remaining_requests,remaining_bytes):
        self.selected.append((ref,others))
        return ref
    def finish(self,*args):self.final=args


class Ranker:
    model='fixture-jev'
    def score(self,page,links,depth):
        scores={}
        for i,link in enumerate(links):
            scores[f'L{i}_target']=.95 if 'graduate' in link.url else .1
            scores[f'L{i}_hub']=.9 if 'careers' in link.url else .05
        return {'model':self.model},{'status':'ok','scores':scores}


def plan(**kwargs):
    return Plan(1,ROOT,('example.org',),**kwargs)


def run(pages,*,p=None,scorer=None):
    t=Transport(pages);s=Recorder();clock=FakeClock()
    result=Crawler(p or plan(),s,t,scorer or Ranker(),clock=clock,sleep=clock.sleep).run()
    return result,s,t


class CrawlerTests(unittest.TestCase):
    def test_best_first_ats_outcome_native_job_and_request_accounting(self):
        pages={ROBOTS:response('User-agent: *\nDisallow:', 'text/plain'),
               ROOT:response('<title>Company</title><a href="/about">About</a><a href="/graduate">Graduate</a>'
                             '<a href="/careers">Careers</a><a href="https://evil.example.net/">External</a>'),
               GRAD:response(NATIVE+b'<a href="'+BOARD.encode()+b'">Apply</a>'),
               CAREERS:response('<a href="/graduate">Graduate again</a>'),
               ABOUT:response('About')}
        r,s,t=run(pages,p=plan(request_limit=4))
        self.assertEqual(t.calls,[ROBOTS,ROOT,GRAD,CAREERS])
        self.assertEqual(r['requests'],4)
        self.assertEqual(s.candidates,[(GRAD+'#0','greenhouse:test')])
        self.assertIsNotNone(s.pages[1][1].jobposting)
        self.assertEqual(s.selected[0][0],ROOT+'#1')
        self.assertTrue(s.final[1])
        # Persist a reservation before its result; robots consumes the same cap.
        self.assertEqual([e[0] for e in s.events],['start']+['reserve','record']*4)

    def test_robots_disallow_and_redirects(self):
        pages={ROBOTS:response('User-agent: *\nDisallow: /private','text/plain'),
               ROOT:response('<a href="/private">Private</a><a href="/careers">Careers</a>'),
               CAREERS:response('',status=302,redirect='https://evil.example.net/') }
        _,s,t=run(pages)
        self.assertEqual(t.calls,[ROBOTS,ROOT,CAREERS])
        self.assertTrue(s.final[1])

    def test_robots_failed_closed_and_budget_includes_robots(self):
        for robots in (response('Blocked',status=403),response('',status=302,redirect=ROOT+'other'),
                       response('<html>challenge</html>','text/html'),response('User-agent: *\nCrawl-delay: 11','text/plain'),
                       response('User-agent: *\nCrawl-delay: 5\nRequest-rate: 1/60','text/plain')):
            _,s,t=run({ROBOTS:robots})
            self.assertEqual(t.calls,[ROBOTS])
            self.assertTrue(s.final[1])
        _,_,t=run({ROBOTS:response('',status=404)},p=plan(request_limit=1))
        self.assertEqual(t.calls,[ROBOTS])

    def test_a_requested_delay_is_kept_and_shared(self):
        from jobwatch.discovery.focused_http import HostPacer
        clock,sent=FakeClock(),[]
        inner=Transport({ROBOTS:response('User-agent: *\nCrawl-delay: 10','text/plain'),ROOT:response('<a href="/careers">Careers</a>'),CAREERS:response('x')})
        class Timed:
            def fetch(self,url,**k):
                sent.append(clock())
                return inner.fetch(url,**k)
        pacer=HostPacer(Timed(),clock=clock,sleep=clock.sleep)
        for _ in range(2):  # the second run asks for robots.txt again and must already wait
            Crawler(plan(),Recorder(),pacer,Ranker(),clock=clock,sleep=clock.sleep).run()
        self.assertEqual([round(b-a) for a,b in zip(sent,sent[1:])],[10]*5)

    def test_same_host_redirect_counts_and_respects_robots(self):
        pages={ROBOTS:response('',status=404),ROOT:response('',status=302,redirect=CAREERS),
               CAREERS:response('Careers')}
        _,s,t=run(pages,p=plan(request_limit=3))
        self.assertEqual(t.calls,[ROBOTS,ROOT,CAREERS])
        reserve=[e for e in s.events if e[0]=='reserve']
        self.assertEqual(reserve[2][2],'redirect')
        self.assertIsNotNone(reserve[2][-1])

    def test_failure_never_silently_degrades_to_unpaid_policy(self):
        class Bad(Ranker):
            def score(self,*args):return {},{'status':'failed'}
        result,s,t=run({ROBOTS:response('',status=404),
            ROOT:response('<a href="/careers">Careers</a>')},scorer=Bad())
        self.assertEqual(t.calls,[ROBOTS,ROOT])
        self.assertEqual(result['reason'],'model_unavailable_or_exhausted')
        self.assertEqual(s.batches[0][2]['status'],'failed')

    def test_robots_rules_after_a_blank_line_are_obeyed(self):
        for text in ('User-agent: *\n\nDisallow: /careers','User-agent: *\nDisallow: /x\n\nUser-agent: *\nDisallow: /careers',
                     'User-agent: *\nDisallow: /*careers$'):
            _,s,t=run({ROBOTS:response(text,'text/plain'),ROOT:response('<a href="/careers">Careers</a>')})
            self.assertEqual(t.calls,[ROBOTS,ROOT],text)
            self.assertTrue(s.final[1])

    def test_board_link_below_the_link_limit_and_padded_addresses(self):
        body='<a href=" /careers\n">Careers</a>'+''.join(f'<a href="/n{i}">n</a>' for i in range(5))+f'<a href="{BOARD}">Jobs</a>'
        page=html_page(ROOT,response(body),3)
        self.assertEqual([l.url for l in page.links],[CAREERS,ROOT+'n0',ROOT+'n1',ROOT+'n2',BOARD])
        self.assertEqual(page.links[0].href,' /careers\n')
        self.assertEqual(page.links[-1].ordinal,6)
        self.assertTrue(page.truncated)
        many=html_page(ROOT,response(''.join(f'<a href="{BOARD}{i}">J</a>' for i in range(9))),3)
        # Three links, then three of the dropped boards from the separately bounded address scan.
        self.assertEqual([l.tag for l in many.links],['a']*3+['address']*3)

    def test_embedded_boards_are_candidates_with_their_own_tag(self):
        script='https://boards.eu.greenhouse.io/embed/job_board/js?for=example'
        body=(f'<a href="/about">About</a><script src="{script}"></script><script src="https://cdn.example.net/x.js"></script>'
              '<iframe src="https://jobs.ashbyhq.com/example/embed?version=2"></iframe><script src="https://www.workable.com/assets/embed.js"></script>')
        r,s,t=run({ROBOTS:response('',status=404),ROOT:response(body),ABOUT:response('x')})
        self.assertEqual([k for _,k in s.candidates],['greenhouse:example','ashby:example'])
        links=s.pages[0][1].links
        self.assertEqual([l.tag for l in links],['a','script','iframe'])
        self.assertEqual(links[1].quote,f'<script src="{script}">')
        self.assertEqual(len({l.ordinal for l in links}),3)
        self.assertNotIn(script,t.calls)

    def test_quoted_board_addresses_anywhere_in_the_source(self):
        body=('<script>var a=1;\n  load("https:\\/\\/api.ashbyhq.com\\/posting-api\\/job-board\\/one",\'https://jobs.lever.co/\'+name);</script>\n'
              '<div data-ashby-url="https://jobs.ashbyhq.com/two" x="{&quot;link&quot;:&quot;https://jobs.ashbyhq.com/three&quot;}"></div>'
              '<script>u="https://boards-api.greenhouse.io/v1/boards/four/jobs";p="{\\"href\\":\\"https://jobs.ashbyhq.com/five\\"}";'
              "F='https://api.lever.co/v0/postings/six?group=team&mode=json';`https://jobs.ashbyhq.com/${slug}`</script>"
              '<a href="https://jobs.ashbyhq.com/seven">x</a><script>"https://jobs.ashbyhq.com/seven"</script>')
        links=html_page(ROOT,response(body),72).links
        self.assertEqual([ats(l.url).key for l in links],['ashby:seven','ashby:one','ashby:two','ashby:three','greenhouse:four','ashby:five','lever:six'])
        self.assertEqual([l.tag for l in links],['a']+['address']*6)
        for l in links:
            self.assertEqual(body.split('\n')[l.line-1][l.column:l.column+len(l.quote)],l.quote)

    def test_provider_addresses_that_name_a_board(self):
        for url,key in (('https://jobs.ashbyhq.com/one/form/talent-community','ashby:one'),('https://api.lever.co/v0/postings/two?mode=json','lever:two'),
                        ('https://boards.eu.greenhouse.io/embed/job_board/js?for=three','greenhouse:three'),
                        ('https://acme.wd3.myworkdayjobs.com/Careers/userHome','workday:acme.wd3.careers'),
                        ('https://boards-api.greenhouse.io/v1/boards/four/jobs','greenhouse:four')):
            self.assertEqual(ats(url).key,key)
        for url in ('https://jobs.ashbyhq.com/one/other/x','https://api.lever.co/v0/postings','https://api.ashbyhq.com/posting-api/job-board',
                    'https://acme.wd3.myworkdayjobs.com/Careers/other','https://boards-api.greenhouse.io/v1/boards'):
            self.assertIsNone(ats(url),url)

    def test_careers_link_survives_long_navigation(self):
        nav=''.join(f'<a href="/n{i}">n</a>' for i in range(9))
        page=html_page(ROOT,response(nav+'<a href="/company">We are hiring</a><a href="/careers">x</a>'),3)
        self.assertEqual([l.url for l in page.links],[ROOT+'n0',ROOT+'n1',ROOT+'n2',ROOT+'company',CAREERS])
        self.assertEqual(page.links[-1].ordinal,10)
        self.assertTrue(page.truncated)

    def test_robots_redirect_only_to_an_approved_host(self):
        www='https://www.example.org/robots.txt'
        for hosts,to,read in ((('example.org','www.example.org'),www,True),(('example.org',),www,False),
                              (('example.org','www.example.org'),'https://www.example.org/x',False)):
            _,s,t=run({ROBOTS:response('',status=308,redirect=to),www:response('User-agent: *\nDisallow: /careers','text/plain'),
                ROOT:response('<a href="/careers">Careers</a>')},p=Plan(1,ROOT,hosts))
            self.assertEqual(t.calls,[ROBOTS,www,ROOT] if read else [ROBOTS])

    def test_low_scores_end_the_run_and_repeated_pages_are_not_fetched(self):
        pages={ROBOTS:response('',status=404),ROOT:response('<a href="/news">News</a><a href="/graduate">G</a><a href="/graduate?team=1">G1</a>'
               '<a href="/de/graduate">DE</a><a href="/it/graduate">IT</a>'),GRAD:response('x'),ROOT+'it/graduate':response('y')}
        class Low(Ranker):
            def score(self,page,links,depth):
                q,r=super().score(page,links,depth)
                for i,l in enumerate(links):
                    if 'news' in l.url:r['scores'].update({f'L{i}_target':.09,f'L{i}_hub':.05})
                return q,r
        r,s,t=run(pages,scorer=Low())
        self.assertEqual(t.calls,[ROBOTS,ROOT,GRAD,ROOT+'it/graduate'])
        self.assertEqual(r['reason'],'only_low_scores_left')
        self.assertTrue(s.final[1])
        self.assertEqual(len(s.batches[0][0]),5)
        with self.assertRaises(ValueError):plan(min_score=1.1)

    def test_a_board_address_built_in_script_needs_one_defining_literal(self):
        api='https://api.ashbyhq.com/posting-api/job-board/'
        def found(script):
            page=html_page(ROOT,response(f'<p>Jobs</p>\n<script>{script}</script>'),9)
            return [(l.url,l.href,l.quote,l.tag) for l in page.links]
        literal="BOARD = 'example'"
        for use in (f"fetch('{api}' + BOARD)",f"fetch(`{api}${{BOARD}}?x=1`)",f"fetch(`{api}${{options.BOARD}}`)"):
            self.assertEqual(found(f"const {literal};\n{use}"),[(api+'example',api,literal,'constant')],use)
        self.assertEqual(found(f"const {literal}; {literal}; f('{api}'+BOARD)")[0][0],api+'example')
        for script in (f"f('{api}'+BOARD)",f"BOARD='a1'; BOARD='b2'; f('{api}'+BOARD)",f"MY_BOARD='example'; f('{api}'+BOARD)",f"x.BOARD='example'; f('{api}'+BOARD)",
                       f"BOARD=pick('example'); f('{api}'+BOARD)","BOARD='example'; f('https://api.example.net/'+BOARD)"):
            self.assertEqual(found(script),[],script)
        # A board that the page also links to is not reported twice.
        page=html_page(ROOT,response(f"<a href='https://jobs.ashbyhq.com/example'>Jobs</a><script>{literal};f('{api}'+BOARD)</script>"),9)
        self.assertEqual([l.tag for l in page.links],['a'])
        r,s,t=run({ROBOTS:response('',status=404),ROOT:response(f"<script>{literal};f('{api}'+BOARD)</script>")})
        self.assertEqual(([k for _,k in s.candidates],t.calls),(['ashby:example'],[ROBOTS,ROOT]))

    def test_the_sites_own_job_feed_is_recorded_and_never_fetched_as_a_page(self):
        tag='<link rel="alternate" type="application/rss+xml" title="Jobs" href="https://example.org/jobs.rss">'
        r,s,t=run({ROBOTS:response('',status=404),ROOT:response(tag)})
        self.assertEqual([(l.url,l.quote,l.tag) for l in s.pages[0][1].links],[(ROOT+'jobs.rss',tag,'feed')])
        self.assertEqual((t.calls,s.candidates),([ROBOTS,ROOT],[]))
        self.assertTrue(s.final[1])  # a page with nothing but a feed address is still an unread shell
        for other in (tag.replace('jobs.rss','blog.rss'),tag.replace('example.org','other.example.net'),tag.replace('alternate','stylesheet'),tag.replace('rss+xml','atom+xml')):
            self.assertEqual(html_page(ROOT,response(other),9).links,[],other)

    def test_other_destinations_are_named_without_becoming_boards(self):
        from jobwatch.discovery.focused import elsewhere
        cases={('https://x.teamtailor.com/jobs','Jobs'):('job_system','teamtailor'),('https://career5.successfactors.eu/career?company=X','Apply'):('job_system','successfactors'),
               ('https://x.fa.em3.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1','Roles'):('job_system','oracle'),('https://harri.com/x','Jobs'):('job_system','harri'),
               ('https://x-careers.example.net/','Our careers'):('other_site',None),('https://www.teamtailor.com/','Teamtailor'):None,('https://news.example.net/','News'):None,
               ('https://example.org/careers','Careers'):None,(BOARD,'Jobs'):None,('https://teamtailor.com.example.net/','x'):None}
        for (url,anchor),want in cases.items():
            self.assertEqual(elsewhere(url,anchor,'a',{'example.org'}),want,url)
            self.assertEqual(ats(url) is not None,url==BOARD)
        self.assertEqual(elsewhere(ROOT+'jobs.rss','','feed',{'example.org'}),('feed','teamtailor'))

    def test_a_workday_application_form_names_its_career_site(self):
        job='https://example.wd3.myworkdayjobs.com/Careers/job/Leeds/Graduate_R1'
        for url in (job,job+'/apply',job.replace('/Careers','/en-GB/Careers')+'/apply'):
            self.assertEqual(ats(url).key,'workday:example.wd3.careers',url)
        for url in (job+'/apply/x',job+'/apply?y=1','https://example.wd3.myworkdayjobs.com/Careers/apply','https://example.wd3.myworkdayjobs.com/apply'):
            self.assertNotEqual(getattr(ats(url),'key',None),'workday:example.wd3.careers',url)

    def test_own_job_list_needs_three_role_links_in_a_job_folder(self):
        def first(*links):
            found=job_list(html_page(CAREERS,response(''.join(f'<a href="{h}">{t}</a>' for h,t in links)),72))
            return found and found.url
        roles=[('/roles/a','Data Analyst'),('/roles/graduate-engineer/','View'),('/roles/c','Software Developer')]
        self.assertEqual(first(('/roles/faq','Questions'),*roles),ROOT+'roles/a')
        self.assertEqual(first(*[(f'/offers/?id={i}','Engineer') for i in range(3)]),ROOT+'offers/?id=0')
        self.assertIsNone(first(*roles[:2],roles[0]))
        self.assertIsNone(first(*[(h.replace('roles','people'),t) for h,t in roles]))
        self.assertIsNone(first(*[(f'/jobs/search?team={t}',t) for t in ('Engineer','Analyst','Designer')]))
        self.assertIsNone(first(*[('https://other.example'+h,t) for h,t in roles]))
        body=''.join(f'<a href="{h}">{t}</a>' for h,t in roles)
        _,s,_=run({ROBOTS:response('',status=404),ROOT:response('<a href="/careers">Careers</a>'),CAREERS:response(body),
                   **{ROOT+h[1:]:response(body) for h,_ in roles}})
        self.assertEqual(s.lists,[CAREERS+'#0'])

    def test_keyword_rules_rank_whole_words_and_are_the_default(self):
        def group(anchor,path='x'):
            page=html_page(ROOT,response(f'<a href="/{path}">{anchor}</a>'),9)
            _,r=KeywordScorer().score(page,page.links,0)
            return {.9:'early',.3:'jobs',.02:'other'}[r['scores']['L0_target']]
        for args in (('Graduates',),('x','early-careers'),('Internships',),('x','summer_interns'),('Apprenticeships',),('Praktikum',)):
            self.assertEqual(group(*args),'early',args)
        for args in (('Careers',),('Join us',),('x','work-with-us'),('Open positions',),('Karriere',),('x','carri%C3%A8res'),('Stellenangebote',)):
            self.assertEqual(group(*args),'jobs',args)
        for args in (('International',),('Internal tools',),('Replacement parts',),('Joint ventures',),('Composition',),('Internet',)):
            self.assertEqual(group(*args),'other',args)
        s,t,clock=Recorder(),Transport({ROBOTS:response('',status=404),CAREERS:response('x'),GRAD:response('y'),
            ROOT:response('<a href="/international">International</a><a href="/careers">Careers</a><a href="/graduate">Graduates</a>')}),FakeClock()
        r=Crawler(plan(),s,t,clock=clock,sleep=clock.sleep).run()
        self.assertEqual(t.calls,[ROBOTS,ROOT,GRAD,CAREERS])
        self.assertEqual((s.events[0],r['reason']),(('start','keyword-rules-v1'),'only_low_scores_left'))

    def test_one_run_checks_listed_boards_the_site_and_the_boards_it_names(self):
        ashby='https://jobs.ashbyhq.com/'
        def page(website):return response('<script>window.x={"organization":{"publicWebsite":"'+website+'"}}</script>')
        pages={ROBOTS:response('',status=404),ashby+'robots.txt':response('',status=404),
               ashby+'acme':page('https://other.example/'),ashby+'acme-hq':page('http://www.example.org'),ashby+'gone':response('',status=404),
               ROOT:response('<a href="/careers">Careers</a>'),
               CAREERS:response(f'<a href="{ashby}acme-hq">Jobs</a><a href="{ashby}partner">Partner</a><a href="{BOARD}">More jobs</a>'),
               ashby+'partner':page('https://partner.example/')}
        boards=tuple((ashby+b,'listed_name') for b in ('acme','acme-hq','gone'))
        r,s,t=run(pages,p=plan(boards=boards,board_checks=5))
        self.assertEqual(r['board_pages'],{'ashby:acme':'other_site','ashby:acme-hq':'same_site','ashby:gone':'absent','ashby:partner':'other_site'})
        self.assertEqual(r['two_way'],['ashby:acme-hq'])
        # The board's page alone, then the three boards the site names; a page read once is not read again.
        self.assertEqual([k for _,k in s.candidates],['page of ashby:acme-hq','ashby:acme-hq','ashby:partner','greenhouse:test'])
        self.assertEqual(t.calls.count(ashby+'acme-hq'),1)
        website=next(p for u,p in s.pages if u==ashby+'acme-hq').links[0]
        self.assertEqual((website.url,website.quote,website.tag),('https://www.example.org/','http://www.example.org','board_website'))
        self.assertEqual([e[2] for e in s.events if e[0]=='reserve' and 'ashby' in e[1]],['robots']+['board_page']*4)

    def test_quick_run_stops_only_when_both_directions_are_proven(self):
        board='https://jobs.lever.co/example'
        pages={ROBOTS:response('',status=404),'https://jobs.lever.co/robots.txt':response('',status=404),
               board:response('<a href="https://example.org">Home</a>'),GRAD:response('x'),
               ROOT:response(f'<a href="/graduate">Graduates</a><a href="/careers">Careers</a>'),CAREERS:response(f'<a href="{board}">Jobs</a>')}
        for quick,more in ((True,[]),(False,[CAREERS])):
            r,s,t=run({**pages,GRAD:response(f'<a href="{board}">Jobs</a>')},p=plan(boards=((board,'listed_name'),),board_checks=1,quick=quick))
            self.assertEqual(t.calls,['https://jobs.lever.co/robots.txt',board,ROBOTS,ROOT,GRAD]+more)
            self.assertEqual(r['reason'],'board_confirmed_both_ways' if quick else 'frontier_exhausted')

    def test_guesses_wait_for_the_site_and_keep_their_share_of_the_budget(self):
        ashby='https://jobs.ashbyhq.com/'
        base={ROBOTS:response('',status=404),ashby+'robots.txt':response('',status=404),ashby+'one':response('',status=404),
              ashby+'two':response('<a href="https://example.org">Home</a>'),ashby+'three':response('x'),CAREERS:response('Nothing here')}
        boards=tuple((ashby+b,'guessed_name') for b in ('one','two','three'))
        silent={**base,ROOT:response('<a href="/careers">Careers</a>')}
        r,s,t=run(silent,p=plan(boards=boards,board_checks=3))
        # Read after the site, and no further than the first that names it.
        self.assertEqual(t.calls,[ROBOTS,ROOT,CAREERS,ashby+'robots.txt',ashby+'one',ashby+'two'])
        self.assertEqual((r['board_pages'],r['two_way']),({'ashby:one':'absent','ashby:two':'same_site'},[]))
        r,s,t=run({**base,ROOT:response(f'<a href="{BOARD}">Jobs</a>')},p=plan(boards=boards,board_checks=3))
        self.assertEqual((t.calls,r['board_pages']),([ROBOTS,ROOT],{}))
        # Seven requests: five stay reserved for three guesses and robots.txt, so the careers page is left unread.
        r,s,t=run(silent,p=plan(boards=boards,board_checks=3,request_limit=7))
        self.assertEqual((r['reason'],CAREERS in t.calls,r['board_pages']['ashby:two']),('fetch_budget_exhausted',False,'same_site'))

    def test_an_unread_site_never_looks_like_a_finished_search(self):
        gone=Response(None,{'headers':[],'omitted_names':[]},None,False,'transport_failure')
        for pages in ({ROBOTS:gone,ROOT:gone},{ROBOTS:response('',status=404),ROOT:response('',status=500)}):
            r,s,_=run(pages)
            self.assertEqual((r['reason'],s.final[:2]),('site_unreadable',('site_unreadable',True)))
        class Lost:
            offline=True
            def fetch(self,url,**_):return gone
        self.assertEqual(Crawler(plan(),Recorder(),Lost(),KeywordScorer(),clock=lambda:0.0,sleep=lambda _:None).run()['reason'],'connection_lost')

    def test_board_pages_need_an_explicit_allowance(self):
        board='https://jobs.ashbyhq.com/example'
        p=plan(boards=((board,'operator'),),board_checks=1)
        for url,allowed in ((board,True),('https://jobs.ashbyhq.com/robots.txt',True),('https://jobs.ashbyhq.com/example/123',False),('https://jobs.ashbyhq.com/',False),
                            ('https://boards.greenhouse.io/test',False),('https://other.example/robots.txt',False)):
            self.assertEqual((p.may_request(url),plan().may_request(url),p.in_scope(url)),(allowed,False,False),url)
        for bad in (dict(boards=((board,'operator'),)),dict(boards=((board,'a hunch'),),board_checks=1),dict(boards=((board+'/123','operator'),),board_checks=1),
                    dict(boards=((BOARD,'operator'),),board_checks=1),dict(board_checks=13)):
            with self.assertRaises(ValueError,msg=str(bad)):plan(**bad)
        _,s,t=run({ROBOTS:response('',status=404),ROOT:response(f'<a href="{board}">Jobs</a>')})
        self.assertEqual((t.calls,[k for _,k in s.candidates]),([ROBOTS,ROOT],['ashby:example']))

    def test_partial_capture_not_parsed(self):
        _,s,t=run({ROBOTS:response('',status=404),ROOT:response(b'x'*2000)},
                  p=plan(byte_limit=1500,page_limit=1500))
        self.assertEqual(t.calls,[ROBOTS,ROOT])
        self.assertFalse(s.pages)
        self.assertTrue(s.final[1])

    def test_url_shape_and_exact_host_scope(self):
        for u in ('http://example.org/','https://127.0.0.1/','https://@example.org/',
                  'https://example.org:444/','https://example.org/%2e%2e/foo',
                  'https://example.org/?token=secret','https://example.org/\\x'):
            self.assertIsNone(url_identity(u),u)
        self.assertEqual(url_identity(ROOT+'a#b'),ROOT+'a')
        self.assertFalse(plan().in_scope('https://jobs.example.org/'))
        with self.assertRaises(ValueError):plan(request_limit=401)

    @unittest.skipUnless(httpx,"Install .[acquisition] for HTTPX transport tests")
    def test_public_dns_and_ip_pinning(self):
        def dns(*args,**kwargs):
            return [(socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443))]
        class Raw(httpx.SyncByteStream):
            def __iter__(self):yield b'ok'
        def handler(request):
            self.assertEqual(request.url.host,'8.8.8.8')
            self.assertEqual(request.headers['host'],'example.org')
            self.assertEqual(request.extensions['sni_hostname'],'example.org')
            self.assertEqual(request.headers['accept-encoding'],'identity')
            return httpx.Response(200,headers={'content-type':'text/html','content-length':'2'},stream=Raw())
        result=PublicTransport(dns,httpx.MockTransport(handler)).fetch(ROOT,byte_limit=10,deadline=time.monotonic()+3)
        self.assertTrue(result.complete)
        self.assertEqual(result.body,b'ok')
        def mixed(*args,**kwargs):
            return [*dns(),(socket.AF_INET,socket.SOCK_STREAM,6,'',('127.0.0.1',443))]
        with self.assertRaises(CaptureError):resolve_public('example.org',mixed)
        # IPv6-only networks wrap an IPv4 address; the wrapped address decides.
        wrapped=lambda ip:(lambda *_,**__:[(None,None,None,None,(ip,443,0,0))])
        self.assertEqual(str(resolve_public('example.org',wrapped('64:ff9b::808:808'))),'64:ff9b::808:808')
        for private in ('64:ff9b::a00:1','64:ff9b::7f00:1','64:ff9b::a9fe:a9fe','64:ff9b:1::808:808','::ffff:8.8.8.8'):
            with self.assertRaises(CaptureError,msg=private):resolve_public('example.org',wrapped(private))
        r=PublicTransport(mixed,httpx.MockTransport(lambda _:self.fail('unsafe dispatch'))).fetch(
            ROOT,byte_limit=10,deadline=time.monotonic()+3)
        self.assertEqual(r.reason,'non_public_address')

    @unittest.skipUnless(httpx and shutil.which('openssl'),"Install .[acquisition] and OpenSSL for the TLS test")
    def test_pinned_connection_authenticates_the_original_hostname(self):
        """Real TLS over loopback: only the socket is redirected, so SNI and certificate checks are the real ones."""
        import httpcore
        with tempfile.TemporaryDirectory() as d:
            cert,key=d+'/c.pem',d+'/k.pem'
            subprocess.run(['openssl','req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:prime256v1','-nodes',
                '-keyout',key,'-out',cert,'-days','2','-subj','/CN=example.org','-addext','subjectAltName=DNS:example.org'],
                check=True,capture_output=True)
            server_tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);server_tls.load_cert_chain(cert,key)
            names,hosts=[],[]
            server_tls.sni_callback=lambda sock,name,ctx:names.append(name)
            class Handler(http.server.BaseHTTPRequestHandler):
                def do_GET(self):
                    hosts.append(self.headers['host'])
                    self.send_response(200);self.send_header('content-type','text/html');self.send_header('content-length','2')
                    self.end_headers();self.wfile.write(b'ok')
                def log_message(self,*args):pass
            class Server(http.server.HTTPServer):
                def handle_error(self,*args):pass  # refused handshakes are expected
            server=Server(('127.0.0.1',0),Handler)
            server.socket=server_tls.wrap_socket(server.socket,server_side=True)
            threading.Thread(target=server.serve_forever,daemon=True).start()
            dialled=[]
            class Loopback(httpcore.SyncBackend):
                def connect_tcp(self,host,port,**kwargs):
                    dialled.append((host,port))
                    return super().connect_tcp('127.0.0.1',server.server_port,**kwargs)
            def fetch(url,trust):
                context=ssl.create_default_context(cafile=cert) if trust else ssl.create_default_context()
                transport=httpx.HTTPTransport(verify=context)
                transport._pool._network_backend=Loopback()
                dns=lambda *a,**k:[(socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443))]
                return PublicTransport(dns,transport).fetch(url,byte_limit=10,deadline=time.monotonic()+5)
            try:
                good=fetch(ROOT,True)
                self.assertEqual((good.status,good.body,good.complete),(200,b'ok',True))
                self.assertEqual((names,hosts,dialled),(['example.org'],['example.org'],[('8.8.8.8',443)]))
                # Certificate for another name, then an untrusted issuer: no response is accepted.
                for url,trust in (('https://other.example/',True),(ROOT,False)):
                    bad=fetch(url,trust)
                    self.assertEqual((bad.status,bad.body,bad.reason),(None,None,'transport_failure'))
                self.assertEqual(hosts,['example.org'])
            finally:
                server.shutdown();server.server_close()

    @unittest.skipUnless(httpx,"Install .[acquisition] for HTTPX Jev tests")
    def test_jev_batch_uses_existing_budgeted_client(self):
        page=html_page(ROOT,response('<title>Careers</title><a href="/graduate">Graduate</a><a href="/careers">Careers</a>'),10)
        def handler(request):
            body=json.loads(request.content)
            self.assertEqual(len(body['questions']),4)
            self.assertEqual(body['state']['page']['url'],ROOT)
            return httpx.Response(200,json={'model':'fixture-jev','answers':{
                k:{'type':'noul','noul':.8} for k in body['questions']}})
        client=JevClient(api_key='fixture',base_url='https://api.typesafe.ai',model='fixture-jev',
            max_calls=1,usd_limit=.05,usd_per_million=.042,transport=httpx.MockTransport(handler))
        try:
            scorer=JevScorer(client)
            q,r=scorer.score(page,page.links,0)
            self.assertEqual(r['status'],'ok')
            self.assertEqual(len(r['scores']),4)
            q,r=scorer.score(page,page.links,0)
            self.assertEqual(r['status'],'budget_exhausted')
        finally:client.close()
