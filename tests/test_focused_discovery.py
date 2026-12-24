from dataclasses import replace
import json
import socket
import time
import unittest

try:
    import httpx
except ImportError:
    httpx=None

from jobwatch.discovery.focused import Crawler, Plan, JevScorer, html_page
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
                       response('<html>challenge</html>','text/html'),response('User-agent: *\nCrawl-delay: 10','text/plain')):
            _,s,t=run({ROBOTS:robots})
            self.assertEqual(t.calls,[ROBOTS])
            self.assertTrue(s.final[1])
        _,_,t=run({ROBOTS:response('',status=404)},p=plan(request_limit=1))
        self.assertEqual(t.calls,[ROBOTS])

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
        r=PublicTransport(mixed,httpx.MockTransport(lambda _:self.fail('unsafe dispatch'))).fetch(
            ROOT,byte_limit=10,deadline=time.monotonic()+3)
        self.assertEqual(r.reason,'non_public_address')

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
