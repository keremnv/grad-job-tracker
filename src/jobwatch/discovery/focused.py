"""Employer-scoped best-first discovery, using the pilot's Jev target/hub policy.

No learned crawler, distillation, agentic search, or authority to activate sources.
The transport, persistence and scorer dependencies are deliberately separable.
"""
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
import heapq
import json
import math
import time
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from jobwatch.discovery.board_addresses import PROVIDERS, from_url
from .focused_http import ROBOTS_AGENT, url_identity
from jobwatch.postgres.acquisition_http import CaptureError, single

POLICY='jev-target-hub-focused-v1'
GOAL='Find UK graduate software engineering, data and AI job listings and early careers application portals.'


@dataclass(frozen=True)
class Plan:
    employer: int
    seed: str
    hosts: tuple[str,...]
    request_limit: int=24
    byte_limit: int=16*1024*1024
    page_limit: int=2*1024*1024
    time_limit_ms: int=120_000
    depth_limit: int=4
    link_limit: int=72
    model_calls: int=24
    decision_budget_usd: float=0.05
    delay_seconds: float=1.0

    def __post_init__(self):
        if type(self.employer) is not int or self.employer<=0 or url_identity(self.seed)!=self.seed:
            raise ValueError('explicit employer and canonical HTTPS seed required')
        if (not isinstance(self.hosts,tuple) or not 1<=len(self.hosts)<=4 or len(set(self.hosts))!=len(self.hosts)
                or any(url_identity('https://'+h+'/')!='https://'+h+'/' for h in self.hosts)
                or urlsplit(self.seed).hostname not in self.hosts):
            raise ValueError('explicit exact approved host scope required')
        for key,high in (('request_limit',400),('byte_limit',64*1024*1024),('page_limit',4*1024*1024),
                         ('time_limit_ms',900_000),('depth_limit',8),('link_limit',120),('model_calls',200)):
            n=getattr(self,key)
            if type(n) is not int or not 1<=n<=high:
                raise ValueError('invalid bounded crawl '+key)
        if (not math.isfinite(self.decision_budget_usd) or not 0<self.decision_budget_usd<=1
                or not math.isfinite(self.delay_seconds) or not 1<=self.delay_seconds<=30
                or self.page_limit>self.byte_limit):
            raise ValueError('invalid crawl budget')

    def in_scope(self,url):
        return url_identity(url)==url and urlsplit(url).hostname in self.hosts


@dataclass(frozen=True)
class Link:
    url: str
    href: str
    anchor: str
    ordinal: int
    quote: str
    line: int
    column: int
    context: str


class Page(HTMLParser):
    """Small evidence-preserving HTML projection; ordinal is the index of an a tag."""
    def __init__(self,url,limit):
        super().__init__(convert_charrefs=True)
        self.url,self.limit=url,limit
        self.links,self.open_link=[],None
        self.ordinal,self.title,self.in_title=0,'',False
        self.context_depth=0
        self.heading=False
        self.heading_text,self.nearby="",""
        self.script,self.jsonld=False,[]
        self.script_start=None
        self.script_start_tag=None
        self.jobposting=None
        self.jobposting_start_tag=None
        self.truncated=False

    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='title':
            self.in_title=True
        if tag in ('h1','h2','h3','h4','h5','h6'):
            self.heading,self.heading_text=True,''
        if tag in ('style','script'):
            self.context_depth+=1
        if tag=='script' and attrs.get('type','').lower()=='application/ld+json':
            self.script,self.jsonld=True,[]
            self.script_start=self.getpos()
            self.script_start_tag=self.get_starttag_text()
        if tag=='a':
            self.close_link()
            ordinal=self.ordinal
            self.ordinal+=1
            href=attrs.get('href')
            if not href or not isinstance(href,str) or len(href)>2048:
                return
            target=url_identity(urljoin(self.url,href))
            if target and len(self.links)<self.limit:
                line,column=self.getpos()
                self.open_link=[target,href,'',ordinal,self.get_starttag_text(),line,column,
                                (self.heading_text+' '+self.nearby).strip()[:400]]
            elif target:
                self.truncated=True

    def close_link(self):
        if self.open_link:
            self.links.append(Link(*self.open_link))
            self.open_link=None

    def handle_endtag(self,tag):
        if tag=='a':
            self.close_link()
        if tag=='title':
            self.in_title=False
        if tag in ('h1','h2','h3','h4','h5','h6'):
            self.heading=False
        if tag in ('style','script'):
            self.context_depth=max(0,self.context_depth-1)
        if tag=='script' and self.script:
            raw=''.join(self.jsonld)
            self.script=False
            try:
                obj=json.loads(raw)
                # Accept a top-level JobPosting or a direct @graph member only.
                rows=obj if isinstance(obj,list) else obj.get('@graph',[obj]) if isinstance(obj,dict) else []
                if isinstance(rows,list) and any(isinstance(x,dict) and
                        (x.get('@type')=='JobPosting' or isinstance(x.get('@type'),list) and 'JobPosting' in x['@type'])
                        for x in rows):
                    self.jobposting=(self.script_start,raw)
                    self.jobposting_start_tag=self.script_start_tag
            except (ValueError,RecursionError):
                pass

    def handle_data(self,data):
        if self.script:
            self.jsonld.append(data)
        if self.context_depth:
            return
        if self.in_title:
            self.title=(self.title+' '+data.strip())[:300]
        if self.open_link:
            self.open_link[2]=(self.open_link[2]+' '+data.strip())[:300]
        elif data.strip():
            self.nearby=(self.nearby+' '+data.strip())[-200:]
        if self.heading:
            self.heading_text=(self.heading_text+' '+data.strip())[:200]

    def close(self):
        super().close()
        self.close_link()


def html_page(url,response,limit):
    if response.status!=200 or not response.complete or response.body is None:
        return None
    try:
        if (single(response.metadata,'content-encoding') or 'identity').lower()!='identity':
            return None
        media=(single(response.metadata,'content-type') or '').split(';')[0].strip().lower()
        if media not in ('text/html','application/xhtml+xml'):
            return None
        page=Page(url,limit)
        text=response.body.decode('utf-8-sig',errors='strict')
        if '\0' in text:
            return None
        page.feed(text)
        page.close()
        return page
    except (UnicodeError,ValueError,RecursionError,CaptureError):
        return None


def model_url(url):
    u=urlsplit(url)
    return urlunsplit((u.scheme,u.netloc,u.path,'',''))


class JevScorer:
    """Reuse the existing budgeted Jev API client; no automatic retry or fallback.

    Target/hub decomposition and priority follow RayenMlayeh/jevcrawl v0.2.0
    and the D1 pilot's constant parent relevance. Questions use a bounded batch.
    """
    def __init__(self,client):
        self.client=client
        self.model=client.model

    def score(self,page,links,depth):
        questions={}
        for i,link in enumerate(links):
            data={'text':link.anchor,'url':model_url(link.url),'context':link.context}
            questions[f'L{i}_target']={'type':'noul','instructions':{'link':data,
                  'question':'Following the link leads directly to a page that answers the goal.'},
                  'criteria':{'true':'The destination page contains the requested recruitment information.',
                              'false':'The destination does not contain it.'}}
            questions[f'L{i}_hub']={'type':'noul','instructions':{'link':data,
                  'question':'Following the link leads to a section likely to contain pages answering the goal.'},
                  'criteria':{'true':'A relevant recruitment index or careers section.',
                              'false':'An unrelated section.'}}
        request={'model':self.model,'replicate':0,'state':{'goal':GOAL,
                  'page':{'url':model_url(page.url),'title':page.title}},'questions':questions}
        receipt=self.client.evaluate(request)
        return request,receipt

    @staticmethod
    def priority(target,hub,depth):
        # Parent relevance 0.5, page weight .2, hub weight .6, depth decay .9.
        return max(target,.6*hub)*.9*.9**(depth+1)


def ats(url):
    for provider in PROVIDERS:
        address=from_url(provider,url)
        if address is not None:
            return address
    return None


class Crawler:
    """Single-worker, bounded run. Store records reservations before dispatch.

    The only input for URL authorization is the explicit immutable Plan.
    Jev cannot create URLs, widen scope, alter robots policy, or assert closure.
    """
    def __init__(self,plan,store,transport,scorer,*,clock=time.monotonic,sleep=time.sleep):
        self.plan,self.store,self.transport,self.scorer=plan,store,transport,scorer
        self.clock,self.sleep=clock,sleep
        self.requests,self.bytes,self.calls=0,0,0
        self.robots,self.last={},{}
        self.frontier,self.seen=[],{plan.seed}
        self.sequence=0
        self.blocked=set()
        self.partial=False
        self.deadline=None

    def budget(self):
        return (self.requests<self.plan.request_limit and self.bytes<self.plan.byte_limit
                and self.clock()<self.deadline)

    def fetch(self,url,purpose,decision=None,parent=None):
        if not self.plan.in_scope(url) or not self.budget():
            return None,None
        host=urlsplit(url).hostname
        if host in self.blocked:
            return None,None
        delay=max(0,self.plan.delay_seconds-(self.clock()-self.last.get(host,-1e9)))
        if self.clock()+delay>=self.deadline:
            return None,None
        if delay:
            self.sleep(delay)
        if not self.budget():
            return None,None
        attempt=self.store.reserve(url,purpose,decision,parent)
        self.requests+=1
        response=self.transport.fetch(url,byte_limit=min(self.plan.page_limit,self.plan.byte_limit-self.bytes),
                                      deadline=self.deadline)
        self.last[host]=self.clock()
        self.bytes+=response.nbytes
        capture=self.store.record(attempt,url,response)
        if response.status in (401,403,429,503):
            self.blocked.add(host)
        if not response.complete:
            self.partial=True
        return response,(attempt,capture)

    def allowed(self,url):
        host=urlsplit(url).hostname
        if host not in self.robots:
            robots='https://'+host+'/robots.txt'
            result,_=self.fetch(robots,'robots')
            policy=None
            if result is not None and result.complete and result.status in (404,410):
                policy=True
            elif result is not None and result.complete and result.status==200:
                try:
                    if (single(result.metadata,'content-encoding') or 'identity').lower()!='identity':
                        raise ValueError()
                    text=result.body.decode('utf-8-sig')
                    if '<html' in text.lower() or '<!doctype' in text.lower():
                        raise ValueError()
                    # urllib.robotparser does not implement all RFC 9309
                    # rule precedence and wildcard details. Refuse rule sets
                    # whose semantics it cannot represent safely. An explicit
                    # deny also wins over any overlapping allow in this slice.
                    if any(line.partition(':')[0].strip().lower() in ('allow','disallow')
                           and any(ch in line.partition(':')[2].split('#',1)[0] for ch in '*$%')
                           for line in text.splitlines()):
                        raise ValueError()
                    policy=RobotFileParser(robots)
                    policy.parse(text.splitlines())
                    entries=[*policy.entries]+([policy.default_entry] if policy.default_entry else [])
                    matching=[e for e in entries if e.applies_to(ROBOTS_AGENT)]
                    if len(matching)>1:
                        # A specific and default group can coexist; select only
                        # the specific group. Multiple matching specific groups
                        # need merged semantics, so defer.
                        matching=[e for e in matching if e is not policy.default_entry] or matching
                    if len(matching)>1:
                        raise ValueError()
                    if matching:
                        matching[0].rulelines.sort(key=lambda r:r.allowance)
                    # Fail closed for requested delays outside this bounded plan.
                    delay=policy.crawl_delay(ROBOTS_AGENT)
                    rate=policy.request_rate(ROBOTS_AGENT)
                    if delay is not None and delay>self.plan.delay_seconds or rate is not None:
                        policy=None
                except (ValueError,UnicodeError,AttributeError,CaptureError):
                    policy=None
            self.robots[host]=policy
        policy=self.robots[host]
        return host not in self.blocked and (policy is True or isinstance(policy,RobotFileParser) and policy.can_fetch(ROBOTS_AGENT,url))

    def page(self,url,decision):
        parent=None
        visited=set()
        for _ in range(3):
            if url in visited or not self.plan.in_scope(url) or not self.allowed(url):
                self.partial=True
                return None,None,None
            visited.add(url)
            response,receipt=self.fetch(url,'page' if parent is None else 'redirect',decision,parent)
            if response is None:
                self.partial=True
                return None,None,None
            if response.status in (301,302,303,307,308) and response.complete:
                parent=receipt[0]
                url=response.metadata.get('redirect')
                if not isinstance(url,str):
                    break
                self.seen.add(url)
                continue
            return url,response,receipt
        self.partial=True
        return None,None,None

    def run(self):
        self.deadline=self.clock()+self.plan.time_limit_ms/1000
        result='frontier_exhausted'
        self.store.start(self.plan,self.scorer.model)
        try:
            heapq.heappush(self.frontier,(-1,0,self.plan.seed,0,None))
            while self.frontier and self.budget():
                _,_,url,depth,link_ref=heapq.heappop(self.frontier)
                # Save selected-link decision with the remaining frontier references.
                decision=None if link_ref is None else self.store.select(link_ref,
                    [x[4] for x in sorted(self.frontier) if x[4] is not None],
                    self.plan.request_limit-self.requests,max(0,self.plan.byte_limit-self.bytes))
                actual,response,receipt=self.page(url,decision)
                if response is None:
                    continue
                page=html_page(actual,response,self.plan.link_limit)
                if page is None:
                    self.partial=True
                    continue
                ids=self.store.document(actual,receipt[1],response,page,decision)
                if page.truncated or not page.links and page.jobposting is None:
                    # No inference of vacancy absence from a script shell or
                    # an empty HTML page. Browser fallback is separate.
                    self.partial=True
                candidates=[]
                for link,lid in zip(page.links,ids,strict=True):
                    address=ats(link.url)
                    if address:
                        self.store.candidate(lid,address,decision)
                    elif depth<self.plan.depth_limit and self.plan.in_scope(link.url) and link.url not in self.seen:
                        self.seen.add(link.url)
                        candidates.append((link,lid))
                # No paid work after a fetch budget has already been exhausted.
                if not self.budget():
                    break
                for i in range(0,len(candidates),24):
                    batch=candidates[i:i+24]
                    if self.calls>=self.plan.model_calls or self.clock()>=self.deadline:
                        result='model_budget_exhausted'
                        self.partial=True
                        break
                    self.calls+=1
                    request,receipt=self.scorer.score(page,[x[0] for x in batch],depth)
                    scored=self.store.scores([x[1] for x in batch],request,receipt,depth)
                    if receipt['status']!='ok':
                        result='model_unavailable_or_exhausted'
                        self.partial=True
                        break
                    for index,((link,_),ref) in enumerate(zip(batch,scored,strict=True)):
                        target,hub=receipt['scores'][f'L{index}_target'],receipt['scores'][f'L{index}_hub']
                        self.sequence+=1
                        heapq.heappush(self.frontier,(-JevScorer.priority(target,hub,depth),self.sequence,link.url,depth+1,ref))
                if result!='frontier_exhausted':
                    break
            if result=='frontier_exhausted' and not self.budget():
                result='fetch_budget_exhausted'
        except Exception:
            self.store.finish('run_failure',True,self.requests,self.bytes,self.calls)
            raise
        self.store.finish(result,self.partial or bool(self.frontier),self.requests,self.bytes,self.calls)
        return {'reason':result,'requests':self.requests,'received_bytes':self.bytes,'model_batches':self.calls}
