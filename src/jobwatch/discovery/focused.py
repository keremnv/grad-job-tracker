"""Employer-scoped best-first discovery, using the pilot's Jev target/hub policy.

No learned crawler, distillation, agentic search, or authority to activate sources.
The transport, persistence and scorer dependencies are deliberately separable.
"""
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
import heapq
import json
import math
import re
import time
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

from jobwatch.discovery.board_addresses import PROVIDERS, from_url, other_system
from .directory_discovery import _hosted_board_url, _official_website_link
from .employer_seeds import site
from .focused_http import ROBOTS_AGENT, url_identity
from .robots import Robots
from jobwatch.postgres.acquisition_http import CaptureError, single

POLICY='jev-target-hub-focused-v2'
KEYWORD_POLICY='keyword-target-hub-focused-v1'
MAX_CRAWL_DELAY=10.0  # seconds; common on large sites, and about ten pages in a default run
BOARD_REASONS=('listed_website','listed_name','guessed_name','operator')
BOARD_ROBOTS=frozenset('https://'+h+'/robots.txt' for h in ('jobs.ashbyhq.com','jobs.lever.co','jobs.eu.lever.co'))
GOAL='Find UK graduate software engineering, data and AI job listings and early careers application portals.'


@dataclass(frozen=True)
class Plan:
    employer: int
    seed: str
    hosts: tuple[str,...]
    request_limit: int=24
    byte_limit: int=16*1024*1024
    page_limit: int=4*1024*1024
    time_limit_ms: int=120_000
    depth_limit: int=4
    link_limit: int=72
    model_calls: int=24
    decision_budget_usd: float=0.05
    delay_seconds: float=1.0
    min_score: float=0.1  # links whose target and hub scores are both lower are recorded, not followed
    boards: tuple[tuple[str,str],...]=()  # board pages to read, each with the reason it was picked; guesses wait until the site has named none
    board_checks: int=0  # board pages one run may read, including those the site itself names
    quick: bool=False  # end at the first board that the site names and that names the site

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
                or not math.isfinite(self.min_score) or not 0<=self.min_score<=1
                or self.page_limit>self.byte_limit):
            raise ValueError('invalid crawl budget')
        if (type(self.board_checks) is not int or not 0<=self.board_checks<=12 or len(self.boards)>self.board_checks
                or len({url for url,_ in self.boards})!=len(self.boards)
                or any(why not in BOARD_REASONS or not (address:=ats(url)) or board_page_url(address)!=url for url,why in self.boards)):
            raise ValueError('board pages must be exact, distinct and within board_checks')

    def in_scope(self,url):
        return url_identity(url)==url and urlsplit(url).hostname in self.hosts

    def may_request(self,url):
        """The employer's own hosts, and with board_checks also the front page of a board and that host's robots.txt."""
        if self.in_scope(url):
            return True
        if not self.board_checks or url_identity(url)!=url:
            return False
        address=ats(url)
        return url in BOARD_ROBOTS or address is not None and board_page_url(address)==url

    def own_site(self,url):
        return site(url) in {site('https://'+h+'/') for h in self.hosts}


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
    tag: str='a'  # script or iframe: the page loads this board instead of linking to it; constant: its script builds the address; feed: the site's own job feed


EMBED_ORDINAL=1_000_000
# A complete quoted address anywhere in the source: script text, page data or an attribute, also JSON- or HTML-escaped.
QUOTED_BOARD=re.compile(r"""(?<=["'`;])https:(?:\\?/){2}[a-z0-9.-]*(?:greenhouse\.io|ashbyhq\.com|lever\.co|workable\.com|"""
                        r"""myworkdayjobs\.com|smartrecruiters\.com)(?:\\?/[^"'`\\\s<>${}&]{1,200}){1,6}(?=\\?["'`]|&quot;|&amp;|&\w)""")
# An address a script builds: a quoted base of one provider followed by a name, which one quoted value in the same page must define.
BUILT_BOARD=re.compile(r"""(["'`])(https://(?:api\.ashbyhq\.com/posting-api/job-board|jobs\.ashbyhq\.com|api(?:\.eu)?\.lever\.co/v0/postings|jobs(?:\.eu)?\.lever\.co|"""
                       r"""boards-api\.greenhouse\.io/v1/boards|boards\.greenhouse\.io|apply\.workable\.com|api\.smartrecruiters\.com/v1/companies)/)"""
                       r"""(?:\1\s*\+\s*([A-Za-z_$][\w$]*)|\$\{([A-Za-z_$][\w$.]*)\})""")
CAREERS=re.compile(r"career|karriere|carri[eè]re|\bstellen|vacature|\bemplois?\b|recrutement|empleo|vacanc|\bjobs?\b|\bhiring\b|\b(join|work (with|for|at)) (us|our)\b|open (roles|positions)|early talent|graduates?\b",re.I)
CAREER_LINKS=24  # navigation must not crowd these out either; many sites put them in a long footer
LANGUAGES=frozenset('ar bg cs da de el en es et fi fr he hi hu id ja ko lt lv nb nl no pl pt ro ru sk sl sv th tr uk vi zh'.split())


def page_key(url):
    """Language versions and filters of one page share a key. `it`, `hr` and `ai` are left out: they are also departments."""
    parts=urlsplit(url)
    path=parts.path.strip('/').lower().split('/')
    if path[0][:2] in LANGUAGES and (len(path[0])==2 or len(path[0])==5 and path[0][2] in '-_'):
        path=path[1:]
    return parts.hostname,'/'.join(path)


class Page(HTMLParser):
    """Small evidence-preserving HTML projection; ordinal is the index of an a tag.

    Script and frame addresses, and quoted addresses anywhere in the source, are kept only when they name an exact board.
    """
    def __init__(self,url,limit):
        super().__init__(convert_charrefs=True)
        self.url,self.limit=url,limit
        self.links,self.open_link=[],None
        self.kept={'board':0,'careers':0,'other':0}
        self.embeds=[]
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
        if tag in ('script','iframe') and len(self.embeds)<self.limit:
            src=attrs.get('src')
            try:
                target=url_identity(urljoin(self.url,src.strip(' \t\r\n\f'))) if src and len(src)<=2048 else None
            except ValueError:
                target=None
            if target and ats(target):
                self.embed(target,src,self.get_starttag_text(),*self.getpos(),tag)
        if tag=='link' and 'alternate' in (attrs.get('rel') or '').lower().split() and (attrs.get('type') or '').lower()=='application/rss+xml':
            href=attrs.get('href')
            try:
                target=url_identity(urljoin(self.url,href)) if href and len(href)<=2048 else None
            except ValueError:
                target=None
            # Teamtailor's documented feed address, announced by a careers site for its own host.
            if target and urlsplit(target).path=='/jobs.rss' and urlsplit(target).hostname==urlsplit(self.url).hostname:
                self.embed(target,href,self.get_starttag_text(),*self.getpos(),'feed')
        if tag=='a':
            self.close_link()
            ordinal=self.ordinal
            self.ordinal+=1
            href=attrs.get('href')
            if not href or not isinstance(href,str) or len(href)>2048:
                return
            try:
                # Browsers ignore surrounding whitespace; the stored href keeps it.
                target=url_identity(urljoin(self.url,href.strip(' \t\r\n\f')))
            except ValueError:
                return
            if target:
                line,column=self.getpos()
                self.open_link=[target,href,'',ordinal,self.get_starttag_text(),line,column,
                                (self.heading_text+' '+self.nearby).strip()[:400]]

    def embed(self,target,href,quote,line,column,tag):
        # Numbered apart from a tags, because one document's ordinals are unique.
        if len(self.embeds)<self.limit:
            self.embeds.append(Link(target,href,'',EMBED_ORDINAL+len(self.embeds),quote,line,column,'',tag))

    def quoted_boards(self,text):
        known={address for x in self.links if (address:=ats(x.url))}
        found=len(self.embeds)
        for m in QUOTED_BOARD.finditer(text):
            target=url_identity(m.group().replace('\\/','/'))
            address=ats(target) if target else None
            if address and address not in known:
                known.add(address)
                self.embed(target,m.group(),m.group(),text.count('\n',0,m.start())+1,m.start()-text.rfind('\n',0,m.start())-1,'address')
        for m in BUILT_BOARD.finditer(text):
            name=(m[3] or m[4]).split('.')[-1]
            values={v[1].lower():v for v in re.finditer(r"""(?<![\w$.])["']?"""+re.escape(name)+r"""["']?\s*[:=]\s*["']([\w-]{2,100})["']""",text)}
            if len(values)!=1:
                continue  # no literal, or several to choose from: not evidence of one board
            v=next(iter(values.values()))
            address=ats(target:=m[2]+v[1])
            if address and address not in known:
                known.add(address)
                # Both halves stay verbatim: the base is the href and the defining literal is the quote.
                self.embed(target,m[2],v[0],text.count('\n',0,v.start())+1,v.start()-text.rfind('\n',0,v.start())-1,'constant')
        self.links+=self.embeds[found:]

    def close_link(self):
        if self.open_link:
            link=Link(*self.open_link)
            self.open_link=None
            # Board and careers links have their own bounds, so navigation cannot crowd them out.
            kind='board' if ats(link.url) else 'careers' if CAREERS.search(link.anchor+' '+re.sub(r'[-_/]',' ',urlsplit(link.url).path)) else 'other'
            if kind=='careers' and self.kept[kind]>=CAREER_LINKS:
                kind='other'
            if self.kept[kind]<self.limit:
                self.kept[kind]+=1
                self.links.append(link)
            else:
                self.truncated=True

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
        self.links+=self.embeds


JOB_FOLDER=re.compile(r'jobs?|roles?|vacanc(y|ies)|offers?|openings?|positions?|opportunit(y|ies)|job-(details?|openings?|description)')
ROLE=re.compile(r'\b(engineer|developer|analyst|scientist|manager|intern(ship)?|graduate|apprentice(ship)?|consultant|designer|administrator|'
                r'specialist|architect|technician|officer|assistant|lead|director|placement|associate|researcher|executive|advis[eo]r|accountant)s?\b',re.I)


def job_list(page):
    """First of at least three role links in one job-named folder on this page's own host, or None.

    A hint that the employer publishes its own list, for review. It says nothing about which jobs are open.
    """
    groups={}
    host=urlsplit(page.url).hostname
    for link in page.links:
        u=urlsplit(link.url)
        parts=u.path.strip('/').split('/')
        folder,leaf=(parts,u.query) if u.query else (parts[:-1],parts[-1])
        if (link.tag!='a' or link.url==page.url or u.hostname!=host or not folder or not JOB_FOLDER.fullmatch(folder[-1].lower()) or not leaf
                or not ROLE.search(link.anchor+' '+re.sub(r'[-_+]',' ',unquote(parts[-1])))):
            continue
        # Search filters (?team=engineering) are not jobs; an identifier must differ between links.
        if u.query and not re.fullmatch(r'(id|job_?id|job|ref|gh_jid|vacancy_?id)=[\w-]+',u.query,re.I):
            continue
        found=groups.setdefault('/'.join(folder),{})
        found.setdefault(link.url,link)
        if len(found)==3:
            return next(iter(found.values()))
    return None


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
        page.quoted_boards(text)
        return page
    except (UnicodeError,ValueError,RecursionError,CaptureError):
        return None


def board_page_url(address):
    """The board's public front page, for the providers whose front page names the employer's website in plain HTML."""
    return _hosted_board_url(address.provider,address.board,address.region) if address.provider in ('ashby','lever') else None


def board_page(url,response):
    """A board's front page reduced to one link: the website it names. Its job links are left to the collectors."""
    if html_page(url,response,1) is None:
        return None
    page=Page(url,1)
    text=response.body.decode('utf-8-sig')
    website,quote,start=_official_website_link(text)
    target=url_identity(website) if website else None
    if target:
        page.links=[Link(target,quote,'',EMBED_ORDINAL,quote,text.count('\n',0,start)+1,start-text.rfind('\n',0,start)-1,'','board_website')]
    return page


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


class KeywordScorer:
    """Free, fixed ranking by the words in a link's text and address; the default. No model and no network.

    Three groups: early-career words first, other recruitment words next, everything else below `min_score`.
    """
    model='keyword-rules-v1'
    EARLY=re.compile(r"graduat|\bearly (careers?|talent)\b|\bintern(s|ships?)?\b|\bplacements?\b|\bapprentic|\bstudents?\b|\bpraktik(um|a|ant)|\bstagiair",re.I)
    JOBS=re.compile(CAREERS.pattern+r"|\bjob|\bjoin\b|\bwork (with|for|at)\b|\bopenings?\b|\bpositions?\b|\bopportunit",re.I)

    def score(self,page,links,depth):
        rows=[link.anchor+' '+unquote(urlsplit(link.url).path) for link in links]
        scores={}
        for i,row in enumerate(rows):
            text=re.sub(r'[-_/.+]+',' ',row)
            target,hub=(.9,.9) if self.EARLY.search(text) else (.3,.6) if self.JOBS.search(text) else (.02,.02)
            scores[f'L{i}_target'],scores[f'L{i}_hub']=target,hub
        return {'model':self.model,'links':rows},{'status':'ok','scores':scores}


def ats(url):
    for provider in PROVIDERS:
        address=from_url(provider,url)
        if address is not None:
            return address
    return None


def elsewhere(url,anchor,tag,hosts):
    """(kind, job system) of a stored link that leads to vacancies this project does not read, or None. For review, never for scope."""
    host=urlsplit(url).hostname
    if tag=='feed':
        return 'feed','teamtailor'
    if ats(url):
        return None
    if system:=other_system(url):
        return 'job_system',system
    if host not in hosts and CAREERS.search(anchor+' '+re.sub(r'[-_/]',' ',urlsplit(url).path)):
        return 'other_site',None
    return None


class Crawler:
    """Single-worker, bounded run. Store records reservations before dispatch.

    The only input for URL authorization is the explicit immutable Plan.
    Jev cannot create URLs, widen scope, alter robots policy, or assert closure.
    """
    def __init__(self,plan,store,transport,scorer=None,*,clock=time.monotonic,sleep=time.sleep):
        self.plan,self.store,self.transport,self.scorer=plan,store,transport,scorer or KeywordScorer()
        self.clock,self.sleep=clock,sleep
        self.requests,self.bytes,self.calls=0,0,0
        self.robots,self.last={},{}
        self.frontier,self.seen=[],{plan.seed}
        self.sequence=0
        self.blocked=set()
        self.slower={}
        self.read,self.low=set(),0
        self.listed=False
        self.checked,self.named={},set()
        self.guesses=[ats(url) for url,why in plan.boards if why=='guessed_name']
        self.partial=False
        self.deadline=None

    def budget(self):
        return (self.requests<self.plan.request_limit and self.bytes<self.plan.byte_limit
                and self.clock()<self.deadline)

    def fetch(self,url,purpose,decision=None,parent=None):
        if not self.plan.may_request(url) or not self.budget():
            return None,None
        host=urlsplit(url).hostname
        if host in self.blocked or host in getattr(self.transport,'refused',()):
            return None,None
        delay=max(0,max(self.plan.delay_seconds,self.slower.get(host,0))-(self.clock()-self.last.get(host,-1e9)))
        if self.clock()+delay>=self.deadline:
            return None,None
        if delay:
            self.sleep(delay)
        if not self.budget():
            return None,None
        turn=getattr(self.transport,'turn',None)  # a transport shared by several runs waits here, before the receipt is opened
        with turn(url,self.deadline) if turn else nullcontext() as reason:
            if reason:
                self.partial=True
                return None,None
            attempt=self.store.reserve(url,purpose,decision,parent)
            self.requests+=1
            response=self.transport.fetch(url,byte_limit=min(self.plan.page_limit,self.plan.byte_limit-self.bytes),
                                          deadline=self.deadline)
            self.bytes+=response.nbytes
            capture=self.store.record(attempt,url,response)
        self.last[host]=self.clock()  # after saving, so stored times show the full delay too
        if response.status in (401,403,429,503):
            self.blocked.add(host)
        if not response.complete:
            self.partial=True
        return response,(attempt,capture)

    def allowed(self,url):
        host=urlsplit(url).hostname
        if host not in self.robots:
            robots='https://'+host+'/robots.txt'
            result,receipt=self.fetch(robots,'robots')
            policy=None
            # RFC 9309 2.3.1.2 follows redirects; only to the robots.txt of another approved host here.
            for _ in range(2):
                to=result.metadata.get('redirect') if result is not None and result.complete and result.status in (301,302,303,307,308) else None
                if not isinstance(to,str) or to==robots or not self.plan.in_scope(to) or urlsplit(to).path!='/robots.txt':
                    break
                result,receipt=self.fetch(to,'robots',None,receipt[0])
            if result is not None and result.complete and result.status in (404,410):
                policy=True
            elif result is not None and result.complete and result.status==200:
                try:
                    if (single(result.metadata,'content-encoding') or 'identity').lower()!='identity':
                        raise ValueError()
                    text=result.body.decode('utf-8-sig')
                    if '<html' in text.lower() or '<!doctype' in text.lower():
                        raise ValueError()
                    policy=Robots(text,ROBOTS_AGENT)
                    # A requested delay is kept; one too long for a bounded run, or any other rate rule, ends it.
                    if policy.request_rate or (policy.crawl_delay or 0)>MAX_CRAWL_DELAY:
                        policy=None
                    elif (policy.crawl_delay or 0)>self.plan.delay_seconds:
                        self.slower[host]=policy.crawl_delay
                        getattr(self.transport,'slower',{})[host]=policy.crawl_delay
                except (ValueError,UnicodeError,CaptureError):
                    policy=None
            self.robots[host]=policy
        policy=self.robots[host]
        u=urlsplit(url)
        return host not in self.blocked and (policy is True or isinstance(policy,Robots)
                                             and policy.allowed(u.path+('?'+u.query if u.query else '')))

    def page(self,url,decision,purpose='page'):
        parent=None
        visited=set()
        for _ in range(3):
            if url in visited or not self.plan.may_request(url) or not self.allowed(url):
                self.partial=True
                return None,None,None
            visited.add(url)
            response,receipt=self.fetch(url,purpose if parent is None else 'redirect',decision,parent)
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

    def check_board(self,address,decision=None):
        """Read a board's own page once and record which website it names. A missing board is a result, not a gap."""
        url=board_page_url(address)
        if url is None or address.key in self.checked or len(self.checked)>=self.plan.board_checks:
            return
        self.checked[address.key]='unreadable'
        actual,response,receipt=self.page(url,decision,'board_page')
        if response is None:
            return
        if response.status in (404,410):
            self.checked[address.key]='absent'
            return
        page=board_page(actual,response)
        found=ats(actual)
        if page is None or found is None or found.key!=address.key:
            self.partial=True
            return
        ids=self.store.document(actual,receipt[1],response,page,decision)
        self.checked[address.key]='no_website' if not ids else 'same_site' if self.plan.own_site(page.links[0].url) else 'other_site'
        if self.checked[address.key]=='same_site':
            self.store.board_page(ids[0],address,decision)

    def room(self):
        """Budget for another page of the site, keeping enough for the guesses and two robots.txt while no board is named."""
        held=len(self.guesses)+2 if self.guesses and not self.named else 0
        return self.budget() and self.requests+held<self.plan.request_limit

    def two_way(self):
        return sorted(k for k in self.named if self.checked.get(k)=='same_site')

    def run(self):
        self.deadline=self.clock()+self.plan.time_limit_ms/1000
        result='frontier_exhausted'
        self.store.start(self.plan,self.scorer.model)
        try:
            for url,why in self.plan.boards:
                if why!='guessed_name':
                    self.check_board(ats(url))
            heapq.heappush(self.frontier,(-1,0,self.plan.seed,0,None))
            while self.frontier and self.room():
                if self.plan.quick and self.two_way():
                    result='board_confirmed_both_ways'
                    break
                _,_,url,depth,link_ref=heapq.heappop(self.frontier)
                if page_key(url) in self.read and link_ref is not None:
                    self.partial=True
                    continue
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
                self.read|={page_key(url),page_key(actual)}
                ids=self.store.document(actual,receipt[1],response,page,decision)
                if page.truncated or all(x.tag=='feed' for x in page.links) and page.jobposting is None:
                    # No inference of vacancy absence from a script shell or
                    # an empty HTML page. Browser fallback is separate.
                    self.partial=True
                # One hint per run; later list pages stay readable in the stored documents.
                if not self.listed and (role:=job_list(page)) is not None:
                    self.store.job_list(ids[page.links.index(role)],decision)
                    self.listed=True
                candidates=[]
                for link,lid in zip(page.links,ids,strict=True):
                    address=ats(link.url)
                    if address:
                        self.store.candidate(lid,address,decision)
                        self.named.add(address.key)
                        self.check_board(address,decision)
                    elif link.tag=='a' and depth<self.plan.depth_limit and self.plan.in_scope(link.url) and link.url not in self.seen:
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
                        if max(target,hub)<self.plan.min_score:
                            self.low+=1
                            continue
                        self.sequence+=1
                        heapq.heappush(self.frontier,(-JevScorer.priority(target,hub,depth),self.sequence,link.url,depth+1,ref))
                if result!='frontier_exhausted':
                    break
            if result=='frontier_exhausted' and not self.room():
                result='fetch_budget_exhausted'
            elif result=='frontier_exhausted' and self.low:
                result='only_low_scores_left'
            if not self.named and 'same_site' not in self.checked.values():
                for address in self.guesses:
                    self.check_board(address)
                    if self.checked.get(address.key)=='same_site':
                        break
            if getattr(self.transport,'offline',False):
                result,self.partial='connection_lost',True  # says nothing about the employer; the run may be repeated
            elif not self.read and result!='board_confirmed_both_ways':
                result,self.partial='site_unreadable',True
        except Exception:
            self.store.finish('run_failure',True,self.requests,self.bytes,self.calls)
            raise
        self.store.finish(result,self.partial or bool(self.frontier or self.low),self.requests,self.bytes,self.calls)
        return {'reason':result,'requests':self.requests,'received_bytes':self.bytes,'model_batches':self.calls,
                'board_pages':dict(self.checked),'two_way':self.two_way()}
