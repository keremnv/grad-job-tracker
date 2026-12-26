"""Append-only focused discovery receipts on the M1/M2/M6 ontology spine."""
from dataclasses import asdict
from datetime import timezone
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit
from uuid import uuid4

from jobwatch.discovery.board_addresses import PROVIDERS, BoardAddress, from_registration
from jobwatch.discovery.board_guess import board_keys, board_names
from jobwatch.discovery.employer_seeds import site
from jobwatch.discovery.focused import Crawler, JevScorer, KeywordScorer, KEYWORD_POLICY, POLICY, Plan, ats, board_page_url, elsewhere
from jobwatch.discovery.focused_http import PublicTransport, USER_AGENT, url_identity
from .acquisition_http import canonical, key, CaptureError
from .acquisition import _header, _now


def _html_offsets(text, positions):
    """Translate HTMLParser's one-based lines / zero-based columns.

    The parser counts LF, not arbitrary Unicode line separators. Traverse only
    once to the few requested positions instead of allocating an offset array
    for every line of a bounded but potentially newline-heavy HTML response.
    """
    offsets={}
    line,start=1,0
    for target,column in sorted(set(positions)):
        if target<1 or column<0:
            raise CaptureError('invalid_html_locator')
        while line<target:
            end=text.find('\n',start)
            if end<0:
                raise CaptureError('invalid_html_locator')
            line,start=line+1,end+1
        offset=start+column
        if offset>len(text):
            raise CaptureError('invalid_html_locator')
        offsets[(target,column)]=offset
    return offsets


def _exact_span(text,start,quote):
    end=start+len(quote)
    if not quote or text[start:end]!=quote:
        raise CaptureError('html_locator_quote_mismatch')
    return start,end


class Store:
    """Owns one fresh run. No re-dispatch on restart or ambiguous reservation."""
    def __init__(self,conn,*,actor):
        if not isinstance(actor,str) or not actor.strip() or len(actor)>256 or '\0' in actor:
            raise ValueError('explicit actor required')
        if not conn.autocommit:
            raise ValueError('idle autocommit connection required')
        self.conn,self.actor=conn,actor
        self.rid=str(uuid4())
        self.count=0
        self.plan=None

    def start(self,plan,model):
        c=self.conn
        self.plan=plan
        # The receipts name the scorer that really ran.
        self.policy,self.ranker=(KEYWORD_POLICY,'keywords') if model==KeywordScorer.model else (POLICY,'jev')
        self.scope='employer:'+str(plan.employer)
        with c.transaction():
            # First-party root must already be registered; no inference from a
            # dataset name or a redirect. Any additional hosts are explicit
            # operator-supplied allowlist entries, never model output.
            employer=c.execute('SELECT careers_url,name FROM jobwatch.employers WHERE id=%s',(plan.employer,)).fetchone()
            root=url_identity(employer['careers_url']) if employer else None
            if not root or urlsplit(root).hostname!=urlsplit(plan.seed).hostname:
                raise ValueError('reviewed employer careers host required')
            definition=canonical({**asdict(plan),'employer_name':employer['name'],
                                  'canonical_careers_url':root,'model':model,'policy':self.policy})
            self.definition=definition
            revision=key(self.policy,definition)
            self.pid=key(self.scope,revision)
            c.execute("SELECT set_config('jobwatch.actor',%s,true)",(self.actor,))
            c.execute("""INSERT INTO jobwatch.acquisition_plans
              (acquisition_plan_id,plan_key,revision,mode,employer,scope_key,scope_definition,
               contract_revision,request_limit,byte_limit,time_limit_ms,decision_budget_usd)
              VALUES (%s,%s,%s,'exploration',%s,%s,%s,%s,%s,%s,%s,%s)
              ON CONFLICT(acquisition_plan_id) DO NOTHING""",
              (self.pid,self.scope,revision,plan.employer,self.scope,definition,self.policy,
               plan.request_limit,plan.byte_limit,plan.time_limit_ms,str(plan.decision_budget_usd)))
            c.execute("""INSERT INTO jobwatch.acquisition_runs
              (acquisition_run_id,plan,scope_key,scope_definition,status,publication_status,registered_at,started_at)
              VALUES (%s,%s,%s,%s,'running','pending',clock_timestamp(),clock_timestamp())""",
              (self.rid,self.pid,self.scope,definition))

    def resource(self,url):
        resource=key('http-resource',url)
        self.conn.execute("""INSERT INTO jobwatch.resources(resource_id,uri,resource_kind)
           VALUES (%s,%s,'web_resource') ON CONFLICT(resource_id) DO NOTHING""",(resource,url))
        if self.conn.execute("SELECT uri FROM jobwatch.resources WHERE resource_id=%s",(resource,)).fetchone()['uri']!=url:
            raise CaptureError('resource_identity_mismatch')
        return resource

    def running(self):
        c=self.conn
        c.execute("SELECT set_config('jobwatch.actor',%s,true)",(self.actor,))
        row=c.execute("""SELECT status,publication_status FROM jobwatch.acquisition_runs
                          WHERE acquisition_run_id=%s FOR UPDATE""",(self.rid,)).fetchone()
        if not row or (row['status'],row['publication_status'])!=('running','pending'):
            raise CaptureError('run_not_pending')

    def reserve(self,url,purpose,decision,parent):
        if not self.plan.may_request(url):
            raise CaptureError('outside_plan')
        c=self.conn
        attempt=str(uuid4())
        with c.transaction():
            self.running()
            current=c.execute("""SELECT count(*) AS n,COALESCE(sum(bytes_received),0) AS bytes,
                count(*) FILTER (WHERE outcome='reserved') AS pending FROM jobwatch.fetch_attempts WHERE run=%s""",(self.rid,)).fetchone()
            if (current['n']!=self.count or current['pending'] or current['n']>=self.plan.request_limit
                    or current['bytes']>=self.plan.byte_limit):
                raise CaptureError('reservation_budget_or_resume')
            resource=self.resource(url)
            c.execute("""INSERT INTO jobwatch.fetch_attempts
              (fetch_attempt_id,run,resource,decision,parent_attempt,parent_relation,purpose,method,
               requested_uri,request_metadata,outcome,reserved_at)
              VALUES (%s,%s,%s,%s,%s,%s,%s,'GET',%s,%s,'reserved',clock_timestamp())""",
              (attempt,self.rid,resource,decision,parent,'redirect' if parent else None,purpose,url,
               canonical({'user-agent':USER_AGENT,'accept-encoding':'identity','accept':'text/html,text/plain,application/xhtml+xml','host':urlsplit(url).hostname})))
        self.count+=1
        return attempt

    def record(self,attempt,url,response):
        c=self.conn
        capture=None
        with c.transaction():
            self.running()
            row=c.execute("""SELECT resource,requested_uri FROM jobwatch.fetch_attempts
                          WHERE fetch_attempt_id=%s AND run=%s AND outcome='reserved'""",(attempt,self.rid)).fetchone()
            if not row or row['requested_uri']!=url:
                raise CaptureError('unknown_attempt')
            at=_now(c)
            if response.body is not None and response.status!=304:
                body=response.body
                digest=sha256(body).hexdigest()
                c.execute("""INSERT INTO jobwatch.payloads(sha256,byte_length,stored_bytes) VALUES (%s,%s,%s)
                  ON CONFLICT(sha256) DO NOTHING""",(digest,len(body),body))
                if bytes(c.execute('SELECT stored_bytes FROM jobwatch.payloads WHERE sha256=%s',(digest,)).fetchone()['stored_bytes'])!=body:
                    raise CaptureError('payload_collision')
                capture=key('http-capture',attempt)
                typ=_header(response.metadata,'content-type')
                c.execute("""INSERT INTO jobwatch.captured_representations
                  (captured_representation_id,run,resource,origin_attempt,payload,kind,completeness,
                   media_type,content_encoding,capture_metadata,captured_at,recorded_at)
                  VALUES (%s,%s,%s,%s,%s,'http_body',%s,%s,%s,%s,%s,%s)""",
                  (capture,self.rid,row['resource'],attempt,digest,'complete' if response.complete else 'partial',
                   typ.split(';')[0].strip().lower() if typ else None,_header(response.metadata,'content-encoding'),
                   canonical(response.metadata),at,at))
            outcome=('response' if response.complete and response.status is not None else
                      'transport_failure' if response.status is None else 'aborted')
            changed=c.execute("""UPDATE jobwatch.fetch_attempts SET outcome=%s,status_code=%s,bytes_received=%s,
              final_uri=%s,response_metadata=%s,dispatched_at=reserved_at,finished_at=%s,result_recorded_at=%s,failure_reason=%s
              WHERE fetch_attempt_id=%s AND run=%s AND outcome='reserved'""",
              (outcome,response.status,response.nbytes,url if response.status is not None else None,
               canonical(response.metadata),at,at,response.reason,attempt,self.rid)).rowcount
            if changed!=1:
                raise CaptureError('invalid_receipt_transition')
        return capture

    def document(self,url,capture,response,page,decision):
        c=self.conn
        body=response.body
        digest=sha256(body).hexdigest()
        # Locators address decoded UTF-8(-BOM) source, not a derived
        # document. source_locator is an FK to another locator, never a path.
        text=body.decode('utf-8-sig',errors='strict')
        positions=[(link.line,link.column) for link in page.links]
        if page.jobposting:
            positions.append(page.jobposting[0])
        offsets=_html_offsets(text,positions)
        doc=key('focused-html',capture,digest)
        operation=key('transformation','focused-html-anchor-projection-v3')
        execution=key('execution',doc,operation)
        with c.transaction():
            self.running()
            row=c.execute("""SELECT payload,resource,completeness FROM jobwatch.captured_representations
              WHERE captured_representation_id=%s AND run=%s""",(capture,self.rid)).fetchone()
            if not row or row['payload']!=digest or row['completeness']!='complete':
                raise CaptureError('invalid_document_capture')
            c.execute("""INSERT INTO jobwatch.transformations VALUES (%s,'focused-html-anchor-projection','v3')
                   ON CONFLICT(transformation_id) DO NOTHING""",(operation,))
            c.execute('INSERT INTO jobwatch.transformation_executions VALUES (%s,%s,clock_timestamp())',(execution,operation))
            c.execute('INSERT INTO jobwatch.execution_input_captures VALUES (%s,%s)',(execution,capture))
            c.execute("""INSERT INTO jobwatch.document_versions
              (document_version_id,content_digest,representation,origin_capture,payload,produced_by)
              VALUES (%s,%s,'html',%s,%s,%s)""",(doc,digest,capture,digest,execution))
            ids=[]
            for link in page.links:
                lid=key('html-link',doc,link.ordinal)
                loc=key('locator',lid)
                start,end=_exact_span(text,offsets[(link.line,link.column)],link.quote)
                c.execute("""INSERT INTO jobwatch.evidence_locators
                  (evidence_locator_id,document,field_path,exact_quote,path_scheme,start_offset,end_offset,offset_unit)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,'unicode_codepoint')""",
                  (loc,doc,str(link.ordinal),link.quote,'html_anchor_ordinal' if link.tag=='a' else 'html_embed_'+link.tag,start,end))
                destination=self.resource(link.url)
                c.execute("""INSERT INTO jobwatch.link_occurrences
                   (link_occurrence_id,document,locator,destination,href,anchor_text,ordinal)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",(lid,doc,loc,destination,link.href,link.anchor,link.ordinal))
                ids.append(lid)
            if page.jobposting:
                (line,column),raw=page.jobposting
                loc=key('jsonld',doc,line,column)
                tag_start=offsets[(line,column)]
                _,body_start=_exact_span(text,tag_start,page.jobposting_start_tag)
                start,end=_exact_span(text,body_start,raw)
                c.execute("""INSERT INTO jobwatch.evidence_locators
                   (evidence_locator_id,document,field_path,exact_quote,path_scheme,start_offset,end_offset,offset_unit)
                   VALUES (%s,%s,%s,%s,'html_jsonld_script',%s,%s,'unicode_codepoint')""",
                   (loc,doc,f'{line}:{column}',raw,start,end))
                self._outcome(row['resource'],loc,execution,decision)
        return ids

    def _outcome(self,resource,locator,execution,decision):
        ident=key('candidate-source',self.rid,locator)
        self.conn.execute("""INSERT INTO jobwatch.discovery_outcomes
          (discovery_outcome_id,run,resource,decision,kind,status,produced_by,recorded_at,employer)
          VALUES (%s,%s,%s,%s,'candidate_source','candidate',%s,clock_timestamp(),%s)
          ON CONFLICT(discovery_outcome_id) DO NOTHING""",
          (ident,self.rid,resource,decision,execution,self.plan.employer))
        self.conn.execute("INSERT INTO jobwatch.discovery_outcome_support VALUES (%s,%s) ON CONFLICT DO NOTHING",(ident,locator))
        return ident

    def candidate(self,lid,address,decision):
        c=self.conn
        with c.transaction():
            self.running()
            row=c.execute("""SELECT l.destination,l.locator,d.produced_by,r.uri
              FROM jobwatch.link_occurrences l JOIN jobwatch.document_versions d ON d.document_version_id=l.document
              JOIN jobwatch.captured_representations cap ON cap.captured_representation_id=d.origin_capture
              JOIN jobwatch.resources r ON r.resource_id=l.destination
              WHERE l.link_occurrence_id=%s AND cap.run=%s""",(lid,self.rid)).fetchone()
            if not row or ats(row['uri'])!=address:
                raise CaptureError('not_observed_ats_address')
            return self._outcome(row['destination'],row['locator'],row['produced_by'],decision)

    def board_page(self,lid,address,decision):
        """The board is the candidate and its own link to the employer's website is the support."""
        c=self.conn
        with c.transaction():
            self.running()
            row=c.execute("""SELECT cap.resource,l.locator,d.produced_by,r.uri,dest.uri website FROM jobwatch.link_occurrences l
              JOIN jobwatch.document_versions d ON d.document_version_id=l.document
              JOIN jobwatch.captured_representations cap ON cap.captured_representation_id=d.origin_capture
              JOIN jobwatch.resources r ON r.resource_id=cap.resource JOIN jobwatch.resources dest ON dest.resource_id=l.destination
              WHERE l.link_occurrence_id=%s AND cap.run=%s""",(lid,self.rid)).fetchone()
            found=ats(row['uri']) if row else None
            if found is None or found.key!=address.key or not self.plan.own_site(row['website']):
                raise CaptureError('board_does_not_name_this_employer')
            return self._outcome(row['resource'],row['locator'],row['produced_by'],decision)

    def job_list(self,lid,decision):
        """The page itself is the candidate; its first role link is the support. Never routable as an ATS board."""
        c=self.conn
        with c.transaction():
            self.running()
            row=c.execute("""SELECT cap.resource,l.locator,d.produced_by FROM jobwatch.link_occurrences l
              JOIN jobwatch.document_versions d ON d.document_version_id=l.document
              JOIN jobwatch.captured_representations cap ON cap.captured_representation_id=d.origin_capture
              WHERE l.link_occurrence_id=%s AND cap.run=%s""",(lid,self.rid)).fetchone()
            if not row:
                raise CaptureError('not_observed_job_list')
            return self._outcome(row['resource'],row['locator'],row['produced_by'],decision)

    def scores(self,links,request,receipt,depth):
        """One scored-batch record, with all links and exact input/output, even on error."""
        c=self.conn
        bid=str(uuid4())
        with c.transaction():
            self.running()
            c.execute("""INSERT INTO jobwatch.acquisition_decisions
               (acquisition_decision_id,plan,kind,outcome,within_run,eligible_candidates_ref,reason,
                policy_parameters,decided_at,recorded_at)
               VALUES (%s,%s,'link_selection','deferred',%s,%s,%s,%s,clock_timestamp(),clock_timestamp())""",
               (bid,self.pid,self.rid,canonical(links),self.ranker+'_scored_batch',
                canonical({'policy':self.policy,'depth':depth,'request':request,'receipt':receipt})))
        return [(bid,lid) for lid in links]

    def select(self,ref,others,remaining_requests,remaining_bytes):
        c=self.conn
        batch,lid=ref
        ident=str(uuid4())
        with c.transaction():
            self.running()
            c.execute("""INSERT INTO jobwatch.acquisition_decisions
               (acquisition_decision_id,plan,kind,outcome,within_run,chosen_link,eligible_candidates_ref,reason,
                policy_parameters,remaining_requests,remaining_bytes,decided_at,recorded_at)
               VALUES (%s,%s,'link_selection','selected',%s,%s,%s,%s,
                  %s,%s,%s,clock_timestamp(),clock_timestamp())""",
               (ident,self.pid,self.rid,lid,canonical([ref,*others]),'best_first_'+self.ranker,canonical({'policy':self.policy,'batch':batch}),
                remaining_requests,remaining_bytes))
        return ident

    def finish(self,reason,partial,requests,received,model_batches):
        c=self.conn
        cov=key('focused-coverage',self.rid)
        with c.transaction():
            self.running()
            at=_now(c)
            c.execute("""INSERT INTO jobwatch.coverage_assessments
              (coverage_assessment_id,run,scope_key,scope_definition,contract_revision,capture_validity,
               enumeration,absence_safe,basis,provider_details,assessed_at,recorded_at)
              VALUES (%s,%s,%s,%s,%s,%s,'not_applicable',false,'focused exploration',%s,%s,%s)""",
              (cov,self.rid,self.scope,self.definition,self.policy,'partial' if partial else 'valid',
               canonical({'requests':requests,'bytes_received':received,'model_batches':model_batches,'reason':reason}),at,at))
            c.execute("""INSERT INTO jobwatch.coverage_evidence_attempts
                 SELECT %s,fetch_attempt_id FROM jobwatch.fetch_attempts WHERE run=%s""",(cov,self.rid))
            c.execute("""INSERT INTO jobwatch.coverage_evidence_captures
                 SELECT %s,captured_representation_id FROM jobwatch.captured_representations WHERE run=%s""",(cov,self.rid))
            c.execute("""UPDATE jobwatch.acquisition_runs SET status=%s,publication_status='not_published',
                    finished_at=%s,result_recorded_at=%s,termination_reason=%s WHERE acquisition_run_id=%s""",
                    ('failed' if reason in ('run_failure','connection_lost') else 'completed',at,at,reason,self.rid))


def run_focused(conn,plan,client=None,*,actor,transport=None):
    """Explicit opt-in entry point only; caller must approve paid and live budgets.

    Links are ranked by free keyword rules unless a fresh JevClient is given.
    No CLI/scheduler registration. Construct a fresh JevClient per plan. Inject
    mock transports for development. A run can never publish a job or source.
    """
    if client is not None and (client.calls!=0 or client.max_calls>plan.model_calls or client.usd_limit>plan.decision_budget_usd):
        raise ValueError('fresh Jev client bounded by this plan required')
    store=Store(conn,actor=actor)
    result=Crawler(plan,store,transport or PublicTransport(),KeywordScorer() if client is None else JevScorer(client)).run()
    return {'run_id':store.rid,**result}


def candidate_sources(conn,run_id):
    """Inspect evidence-backed candidates, not verified boards or job records.

    Explicit later verification/staging uses the existing M6b boundary. Native
    JobPosting pages remain candidate sources pending a dedicated publisher.
    """
    rows=conn.execute("""SELECT o.discovery_outcome_id,o.employer,r.uri,l.exact_quote,l.path_scheme,d.document_version_id,
             d.origin_capture, o.recorded_at, page.uri page_uri, cap.captured_at
           FROM jobwatch.discovery_outcomes o JOIN jobwatch.resources r ON r.resource_id=o.resource
           JOIN jobwatch.discovery_outcome_support s ON s.discovery_outcome_id=o.discovery_outcome_id
           JOIN jobwatch.evidence_locators l ON l.evidence_locator_id=s.support_evidence_locator_id
           JOIN jobwatch.document_versions d ON d.document_version_id=l.document
           JOIN jobwatch.captured_representations cap ON cap.captured_representation_id=d.origin_capture
           JOIN jobwatch.resources page ON page.resource_id=cap.resource
           WHERE o.run=%s AND o.kind='candidate_source' ORDER BY o.recorded_at,o.discovery_outcome_id""",(run_id,)).fetchall()
    return [{**row,'board_address':asdict(address) if (address:=ats(row['uri'])) else None,
             'source_kind':'ats_board' if address else 'job_posting' if row['path_scheme']=='html_jsonld_script' else 'own_job_list'}
            for row in rows]


def other_destinations(conn,run_id):
    """Where else a run's stored pages send applicants: job systems nothing here collects, and careers links to hosts outside the scope.

    Read-only and for review. It creates no candidate and never widens a scope: the other host may be a partner, a charity or a news site.
    `feed` means the site itself announces Teamtailor's job feed on its own host, so the site is the job system's own page.
    """
    run=conn.execute("""SELECT scope_definition FROM jobwatch.acquisition_runs WHERE acquisition_run_id=%s""",(run_id,)).fetchone()
    if not run:
        raise ValueError('unknown run')
    hosts=set(json.loads(run['scope_definition'])['hosts'])
    found={}
    for r in conn.execute("""SELECT dest.uri,page.uri page_uri,l.anchor_text,loc.exact_quote,loc.path_scheme,cap.captured_at
          FROM jobwatch.link_occurrences l JOIN jobwatch.resources dest ON dest.resource_id=l.destination
          JOIN jobwatch.evidence_locators loc ON loc.evidence_locator_id=l.locator
          JOIN jobwatch.document_versions d ON d.document_version_id=l.document
          JOIN jobwatch.captured_representations cap ON cap.captured_representation_id=d.origin_capture
          JOIN jobwatch.resources page ON page.resource_id=cap.resource
          WHERE cap.run=%s AND loc.path_scheme IN ('html_anchor_ordinal','html_embed_feed') ORDER BY cap.captured_at,l.ordinal""",(run_id,)).fetchall():
        kind=elsewhere(r['uri'],r['anchor_text'],'feed' if r['path_scheme']=='html_embed_feed' else 'a',hosts)
        if kind:
            row=found.setdefault((urlsplit(r['uri']).hostname,kind[0]),{'host':urlsplit(r['uri']).hostname,'kind':kind[0],'system':kind[1],'uri':r['uri'],
                'exact_quote':r['exact_quote'],'first_page':r['page_uri'],'captured_at':r['captured_at'],'pages':set()})
            row['pages'].add(r['page_uri'])
    return sorted(({**row,'pages':len(row['pages'])} for row in found.values()),key=lambda r:(r['kind']=='other_site',-r['pages'],r['host']))


def board_evidence(conn,run_id):
    """What one run proves about each board, in both directions, from its stored pages. Read-only; a verdict is not a review.

    both_ways        the site names the board and the board's page names the site
    site_only        only the site names it; the board's page was not read, or names no website
    board_only       only the board's page names the site
    conflict         the site names it, but its page names another website
    other_site       a listed or guessed board that names another website
    not_confirmed    a listed or guessed board that is missing, unreadable or names no website

    Another website is not another employer: in the offline evaluation 12 of 15 such boards were the same firm or group on a second domain.
    """
    run=conn.execute("""SELECT scope_definition FROM jobwatch.acquisition_runs WHERE acquisition_run_id=%s""",(run_id,)).fetchone()
    if not run:
        raise ValueError('unknown run')
    scope=json.loads(run['scope_definition'])
    own={site('https://'+h+'/') for h in scope['hosts']}
    boards={}
    def board(uri):
        address=ats(uri)
        return boards.setdefault(address.key,{**asdict(address),'picked_because':None,'named_by_site':None,'named_on':None,'named_at':None,'page':'not_read','website':None,'website_quote':None})
    for uri,why in scope.get('boards',()):
        board(uri)['picked_because']=why
    for r in candidate_sources(conn,run_id):
        if r['board_address'] and r['path_scheme']!='html_embed_board_website':
            row=board(r['uri'])
            if not row['named_by_site']:
                row.update(named_by_site=r['discovery_outcome_id'],named_on=r['page_uri'],named_at=r['captured_at'])
    for r in conn.execute("""SELECT f.requested_uri uri,f.status_code status,dest.uri website,loc.exact_quote quote,d.document_version_id doc
          FROM jobwatch.fetch_attempts f LEFT JOIN jobwatch.captured_representations cap ON cap.origin_attempt=f.fetch_attempt_id
          LEFT JOIN jobwatch.document_versions d ON d.origin_capture=cap.captured_representation_id
          LEFT JOIN jobwatch.link_occurrences l ON l.document=d.document_version_id
          LEFT JOIN jobwatch.evidence_locators loc ON loc.evidence_locator_id=l.locator
          LEFT JOIN jobwatch.resources dest ON dest.resource_id=l.destination
          WHERE f.run=%s AND f.purpose='board_page' ORDER BY f.reserved_at""",(run_id,)).fetchall():
        board(r['uri']).update(page='absent' if r['status'] in (404,410) else 'unreadable' if not r['doc'] else 'no_website' if not r['website']
                               else 'same_site' if site(r['website']) in own else 'other_site',website=r['website'],website_quote=r['quote'])
    for row in boards.values():
        named,page=bool(row['named_by_site']),row['page']
        row['evidence']=(('both_ways' if page=='same_site' else 'conflict' if page=='other_site' else 'site_only') if named else
                         {'same_site':'board_only','other_site':'other_site'}.get(page,'not_confirmed'))
    return boards


def record_board_evidence(conn,run_id,board_key):
    """Give a routed board the identity result that a run's stored pages already prove, without new requests.

    Only two-way evidence is recorded, and the activation checks on reviews, websites and caps still apply.
    """
    from jobwatch.discovery.directory_discovery import IdentityCheckResult
    from .source_registration import save_identity
    row=board_evidence(conn,run_id).get(board_key)
    if not row or row['evidence']!='both_ways':
        raise ValueError('run does not prove this board in both directions')
    result=IdentityCheckResult(status='verified_official_link',official_website=row['website'],careers_url=row['named_on'],
        evidence=f"{row['named_on']} names {board_key}; its page names {row['website']} (acquisition run {run_id})",
        checked_at=row['named_at'].astimezone(timezone.utc).isoformat(),requests_made=0,bytes_read=0)
    save_identity(conn,board_key,(row['provider'],row['board'].lower(),row['region']),result,method='focused_run',run=run_id)
    return result


def listed_boards(conn,name,website):
    """Boards already on file that may be this employer's, best reason first. Local search only; nothing here is proof."""
    keys,own=board_keys(name,website),site(website)
    if own is None:
        raise ValueError('employer website required')
    found={}
    for r in conn.execute("""SELECT provider_hint,board_hint,board_url,posting_url,website_hint,NULL region FROM jobwatch.employer_registrations
              WHERE provider_hint=ANY(%s) AND (strpos(lower(website_hint),%s)>0 OR regexp_replace(lower(board_hint),'[^a-z0-9]','','g')=ANY(%s))
            UNION ALL SELECT provider,board,NULL,NULL,official_website,region FROM jobwatch.discovered_boards
              WHERE strpos(lower(official_website),%s)>0 OR regexp_replace(lower(board),'[^a-z0-9]','','g')=ANY(%s)""",
              (list(PROVIDERS),own,keys,own,keys)).fetchall():
        address=BoardAddress(r['provider_hint'],r['board_hint'],r['region']) if r['region'] else from_registration(r)
        if address:
            why='listed_website' if r['website_hint'] and site(r['website_hint'])==own else 'listed_name'
            if why=='listed_website' or address.key not in found and re.sub('[^a-z0-9]','',address.board.lower()) in keys:
                found[address.key]=(address,why)
    return sorted(found.values(),key=lambda x:(x[1]!='listed_website',keys.index(k) if (k:=re.sub('[^a-z0-9]','',x[0].board.lower())) in keys else 99,x[0].key))


def discovery_plan(conn,employer,*,quick=False,guess=False,board_checks=6,**limits):
    """One bounded plan for a registered employer: boards on file, then its website, then guessed names if the site named none.

    quick  stop at the first board proven in both directions; otherwise look for further boards and own job lists too
    guess  allow board names that are on no list; worthwhile for young technology firms, rarely for large employers
    """
    row=conn.execute('SELECT name,careers_url FROM jobwatch.employers WHERE id=%s',(employer,)).fetchone()
    # A recorded board address is not a website: the board cannot vouch for itself.
    seed=url_identity(row['careers_url']) if row and row['careers_url'] and not ats(row['careers_url']) else None
    if not seed or site(seed) is None:
        raise ValueError('reviewed employer website required')
    host=urlsplit(seed).hostname
    base=host.removeprefix('www.')
    boards={url:why for address,why in listed_boards(conn,row['name'],seed) if (url:=board_page_url(address))}
    if guess:
        for board in board_names(row['name'],seed):
            for provider in ('ashby','lever'):
                url=board_page_url(BoardAddress(provider,board))
                if url.lower() not in {u.lower() for u in boards}:
                    boards[url]='guessed_name'
    hosts=dict.fromkeys(h for h in (host,'www.'+base,base,'careers.'+base,'jobs.'+base) if not h.startswith(('www.careers.','www.jobs.','careers.careers.','jobs.jobs.')))
    return Plan(employer,seed,tuple(hosts)[:4],boards=tuple(boards.items())[:board_checks],board_checks=board_checks,quick=quick,
                **{'request_limit':24+board_checks+2,**limits})


def register_crawl_candidate(conn,outcome_id,*,actor):
    """Opt-in handoff to M6a/M6b; no new employer, review, board or source.

    The projection derives from the captured HTML and recorded employer context.
    Link it formally to that document and its transformation input, not merely
    to an outcome ID in a JSON blob. M6b requires accepted review before routing.
    """
    from jobwatch.discovery.employer_seeds import candidate_from_row
    from jobwatch.postgres.employer_registration import register_candidate
    with conn.transaction():
        rows=conn.execute("""SELECT o.employer,o.recorded_at,r.uri AS board_url,run.scope_definition,
             CASE WHEN link.destination=o.resource THEN parent.uri ELSE dest.uri END AS website,parent.uri AS parent_url,d.document_version_id,d.content_digest,
             l.exact_quote,cap.captured_at
          FROM jobwatch.discovery_outcomes o JOIN jobwatch.resources r ON r.resource_id=o.resource
          JOIN jobwatch.acquisition_runs run ON run.acquisition_run_id=o.run
          JOIN jobwatch.discovery_outcome_support s ON s.discovery_outcome_id=o.discovery_outcome_id
          JOIN jobwatch.evidence_locators l ON l.evidence_locator_id=s.support_evidence_locator_id
          JOIN jobwatch.link_occurrences link ON link.locator=l.evidence_locator_id
          JOIN jobwatch.resources dest ON dest.resource_id=link.destination
          JOIN jobwatch.document_versions d ON d.document_version_id=l.document
          JOIN jobwatch.captured_representations cap ON cap.captured_representation_id=d.origin_capture
          JOIN jobwatch.resources parent ON parent.resource_id=cap.resource
          -- A site's page that links to the board, or the board's own page that links to the site.
          WHERE o.discovery_outcome_id=%s AND o.kind='candidate_source' AND o.status='candidate'
          AND (link.destination=o.resource OR cap.resource=o.resource AND l.path_scheme='html_embed_board_website')
          AND run.status='completed' AND cap.run=o.run AND cap.completeness='complete'""",(outcome_id,)).fetchall()
        if len(rows)!=1:
            raise ValueError('one completed captured ATS-link outcome required')
        r=rows[0]
        address=ats(r['board_url'])
        if not address:
            raise ValueError('outcome does not identify an ATS board')
        row={'name':json.loads(r['scope_definition'])['employer_name'],'website':r['website'],'provider':address.provider,'board':address.board,
             'board_url':r['board_url'],'discovery_outcome_id':outcome_id,'parent_document_id':r['document_version_id']}
        candidate=candidate_from_row('focused_crawl',row,source_uri=r['parent_url'],
            snapshot_sha256=r['content_digest'],row_locator='discovery:'+outcome_id,observed_at=r['captured_at'])
        rid,inserted=register_candidate(conn,candidate,actor=actor)
        projection=conn.execute("""SELECT projection,produced_by FROM jobwatch.employer_registrations
             WHERE registration_id=%s""",(rid,)).fetchone()
        conn.execute("""INSERT INTO jobwatch.document_derivations VALUES (%s,%s) ON CONFLICT DO NOTHING""",
                     (projection['projection'],r['document_version_id']))
        conn.execute("""INSERT INTO jobwatch.execution_input_documents VALUES (%s,%s) ON CONFLICT DO NOTHING""",
                     (projection['produced_by'],r['document_version_id']))
        return rid,inserted
