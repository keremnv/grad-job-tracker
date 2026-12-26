"""Conservative matching and bounded candidate retrieval on immutable public evidence."""
from collections import Counter
from math import log
import re
import unicodedata

from jobwatch.analysis.common import AnalysisError,digest
from jobwatch.identity import exact_url

RELATIONS=('opportunity','programme','application_route')
RULE_POLICY={'revision':'c5-shadow-v1'}
BLOCK_POLICY={'revision':'c5-lexical-v1','per_route':3,'max_candidates':30}
WORD_POLICY={'revision':'c5-record-words-v1','per_route':20,'max_candidates':30}
MODEL_POLICY={'revision':'shadow-uncalibrated-v1','accept':0.90,'opposing_max':0.10}
MAX_POPULATION=5000
MAX_TEXT=16000
FIELDS=('version','key','cross_site_key','company','title','location','url','application_url','description','description_truncated','origin','evidence_digest','artifacts')


def norm(s):
    return ' '.join(re.findall(r'[^\W_]+',unicodedata.normalize('NFKC',s).casefold()))


def url(s):
    try:
        return exact_url(s) if s else ''
    except (ValueError,TypeError):
        return ''


def specific(s):
    # Deliberately small allowlist of *specific* ATS routes; query/fragments
    # remain significant. Never treat generic careers/portal URLs as identity.
    from urllib.parse import urlsplit
    u=urlsplit(url(s))
    host=u.hostname or ''
    path=u.path
    ident=r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}'
    if host in {'boards.greenhouse.io','job-boards.greenhouse.io','boards.eu.greenhouse.io','job-boards.eu.greenhouse.io'}:
        return bool(re.fullmatch(r'/[^/]+/jobs/\d+(?:/apply)?/?',path))
    if host in {'jobs.lever.co','jobs.eu.lever.co','jobs.ashbyhq.com'}:
        return bool(re.fullmatch(r'/[^/]+/'+ident+r'(?:/application|/apply)?/?',path))
    return False


def validate_record(record):
    if set(record)!=set(FIELDS) or not all(isinstance(record[k],str) for k in FIELDS if k not in ('artifacts','description_truncated')):
        raise AnalysisError('unexpected_resolution_fields')
    if type(record['description_truncated'])!=bool:
        raise AnalysisError('invalid_truncation_flag')
    if not all(record[k] for k in ('version','key','title','evidence_digest','origin')):
        raise AnalysisError('missing_resolution_identity')
    if not re.fullmatch('[0-9a-f]{64}',record['evidence_digest']):
        raise AnalysisError('invalid_evidence_digest')
    if not isinstance(record['artifacts'],list) or len(record['artifacts'])>8:
        raise AnalysisError('invalid_resolution_artifacts')
    for item in record['artifacts']:
        if set(item)!={'artifact','node','output_digest','value'} or item['node']!='timing' or digest(item['value'])!=item['output_digest']:
            raise AnalysisError('invalid_resolution_artifact')
    if len({a['node'] for a in record['artifacts']})!=len(record['artifacts']):
        raise AnalysisError('ambiguous_artifact_selection')
    if len(record['description'])>MAX_TEXT:
        raise AnalysisError('resolution_description_limit')
    if any(len(record[k])>4096 for k in FIELDS if k not in ('description','artifacts','description_truncated')):
        raise AnalysisError('resolution_field_limit')
    return record


def fingerprint(text):
    value=norm(text)
    return digest(value) if len(value)>=300 else ''


def compact(r):
    validate_record(r)
    return {'version':r['version'],'key':r['key'],'cross_site_key':r['cross_site_key'],'company':norm(r['company']),
            'title':norm(r['title']),'location':norm(r['location']),
            'url':url(r['url']),'route':url(r['application_url']) if specific(r['application_url']) else '',
            'fingerprint':'' if r['description_truncated'] else fingerprint(r['description']),'terms':norm(r['title']).split()+norm(r['description'])[:2000].split()}


def trigrams(s):
    s='  '+s+'  '
    return {s[i:i+3] for i in range(len(s)-2)} if s.strip() else set()


def jaccard(a,b):
    return len(a&b)/len(a|b) if a and b else 0.0


def candidates(query,population,block_policy):
    """Reference exhaustive lexical scorer on a bounded, frozen version population.
    
    Exact routes and ranked top-k (ties retained); no employer-only or location gate.
    Record excluded candidates; never treat non-selection as a negative label.
    """
    if set(block_policy)!=set(BLOCK_POLICY) or block_policy['revision'] not in (BLOCK_POLICY['revision'], WORD_POLICY['revision']):
        raise AnalysisError('invalid_block_policy')
    k,cap=block_policy['per_route'],block_policy['max_candidates']
    if type(k)!=int or type(cap)!=int or not 1<=k<=20 or not 1<=cap<=200:
        raise AnalysisError('invalid_block_budget')
    if len(population)>MAX_POPULATION or len({r['version'] for r in population})!=len(population):
        raise AnalysisError('unbounded_or_duplicate_population')
    if query['version'] in {r['version'] for r in population}:
        raise AnalysisError('self_in_population')
    if block_policy['revision']==WORD_POLICY['revision']:
        from .word_index import WordIndex
        rows = WordIndex(population).rank(query, k)
        return {'query':query['version'],'population_digest':digest(population),'population_count':len(population),
                'selected':rows[:cap],'budget_excluded':rows[cap:],'nonretrieved_count':len(population)-len(rows)}
    # Compute BM25 over the same frozen population; not a second persistent index.
    docs=[Counter(r['terms']) for r in population]
    n=len(docs)
    av=sum(sum(d.values()) for d in docs)/max(n,1) or 1
    qt=set(query['terms'])
    df=Counter(t for d in docs for t in d if t in qt)
    route_scores={'trigram':{},'bm25':{}}
    reasons={}
    scores={}
    def add(v,reason):
        reasons.setdefault(v,set()).add(reason)
    for r,d in zip(population,docs,strict=True):
        v=r['version']
        for key,label in [('key','scoped_key'),('cross_site_key','workday_cross_site_key'),('url','exact_advert_url'),('route','specific_route'),('fingerprint','description_fingerprint')]:
            if query[key] and query[key]==r[key]:
                add(v,label)
        t=jaccard(trigrams(query['title']),trigrams(r['title']))
        l=jaccard(trigrams(query['location']),trigrams(r['location']))
        tri=t+0.25*l if t else 0
        bm=sum(log(1+(n-df[w]+.5)/(df[w]+.5))*d[w]*2.2/(d[w]+1.2*(.25+.75*sum(d.values())/av)) for w in sorted(qt) if d[w])
        scores[v]={'trigram':round(tri,8),'bm25':round(bm,8)}
        for route in route_scores:
            if scores[v][route]>0:
                route_scores[route][v]=scores[v][route]
    for route,values in route_scores.items():
        ordered=sorted(values.values(),reverse=True)
        if ordered:
            cutoff=ordered[min(k,len(ordered))-1]
            for v,s in values.items():
                if s>=cutoff:
                    add(v,route)
    exact={'scoped_key','workday_cross_site_key','exact_advert_url','specific_route','description_fingerprint'}
    ranked=sorted(reasons,key=lambda v:(-len(reasons[v]&exact),-len(reasons[v]),-scores[v]['trigram'],-scores[v]['bm25'],v))
    rows=[{'version':v,'reasons':sorted(reasons[v]),'scores':scores[v]} for v in ranked]
    return {'query':query['version'],'population_digest':digest(population),'population_count':n,
            'selected':rows[:cap],'budget_excluded':rows[cap:],'nonretrieved_count':n-len(rows)}


def supported_starts(record):
    values=set()
    for a in record['artifacts']:
        if a['node']=='timing':
            for c in a['value'].get('candidates',[]):
                d=c.get('detail',{})
                v=d.get('normalised_value','')
                if not c.get('review_reasons') and d.get('kind') in ('employment_start','intake') and isinstance(v,str) and re.fullmatch(r'\d{4}(?:-\d{2}){1,2}',v):
                    values.add(v[:4])
    return values


def rules(left,right,relation,rule_policy):
    if relation not in RELATIONS or rule_policy!=RULE_POLICY:
        raise AnalysisError('unsupported_resolution_contract')
    validate_record(left); validate_record(right)
    a,b=compact(left),compact(right)
    same={name:bool(a[name] and a[name]==b[name]) for name in ('key','company','title','location','url','route','fingerprint')}
    x,y=supported_starts(left),supported_starts(right)
    conflict=bool(x and y and x.isdisjoint(y))
    verdict='unresolved'
    reasons=['insufficient_decisive_evidence']
    if relation=='application_route':
        if a['route'] and b['route']:
            verdict='same' if same['route'] else 'different'
            reasons=['exact_specific_route' if verdict=='same' else 'distinct_specific_routes']
    elif relation=='opportunity':
        # Even same native ID can be reused. Require stronger observed consistency.
        if conflict:
            reasons=['conflicting_explicit_start_years']
        elif (same['route'] or same['key']) and all(same[k] for k in ('company','title','location','fingerprint')):
            verdict='same'
            reasons=['specific_route_or_scoped_key_and_matching_substantial_fields']
    # No general programme equivalence rule exists yet.
    return {'relation':relation,'verdict':verdict,'reasons':reasons,'signals':same,
            'start_years':{'left':sorted(x),'right':sorted(y)},'veto_same':relation=='opportunity' and conflict}


def public_side(record):
    """Explicit allowlist: no owner records, internal IDs, labels or retrieval scores."""
    validate_record(record)
    return {**{k:record[k] for k in ('company','title','location','url','application_url','description','description_truncated')},
            'interpreted_start_years_not_source_statements':sorted(supported_starts(record))}


QUESTIONS={
    'opportunity':'The two adverts are for the same particular recruitment opportunity and intake, not merely related roles or the same programme.',
    'programme':'The two adverts belong to the same named recruitment programme operated by the same employer.',
    'application_route':'The two adverts explicitly use the same specific application destination, not just the same portal.',
}


def question(left,right,relation,model_config):
    if relation not in RELATIONS or set(model_config)!={'model','replicate'} or not all(isinstance(v,str) and v for v in model_config.values()):
        raise AnalysisError('invalid_model_config')
    q=QUESTIONS[relation]
    return {'model':model_config['model'],'replicate':model_config['replicate'],'state':{'left':public_side(left),'right':public_side(right)},
        'questions':{
          'same':{'type':'noul','instructions':{'question':q},'criteria':{'true':'Both attributed records provide positive evidence that establishes this relation.','false':'The evidence is insufficient, contradictory, or establishes a different relation.'}},
          'different':{'type':'noul','instructions':{'question':'Decisive evidence contradicts the following statement: '+q},'criteria':{'true':'Explicit incompatible evidence establishes that the relation does not hold.','false':'The evidence is missing, ambiguous, or supports the relation.'}}}}


def hybrid(deterministic_assessment,jev_question,response_receipt,threshold_policy):
    if set(threshold_policy)!=set(MODEL_POLICY) or threshold_policy['revision']!=MODEL_POLICY['revision']:
        raise AnalysisError('invalid_threshold_policy')
    accept,opposing=threshold_policy['accept'],threshold_policy['opposing_max']
    if not 0.5<accept<=1 or not 0<=opposing<0.5:
        raise AnalysisError('invalid_thresholds')
    if deterministic_assessment['verdict']!='unresolved':
        if response_receipt!={'status':'not_needed'}:
            raise AnalysisError('unexpected_model_for_decisive_rule')
        return {**deterministic_assessment,'model_status':'not_needed'}
    if response_receipt.get('request_digest')!=digest(jev_question):
        raise AnalysisError('receipt_request_mismatch')
    status=response_receipt.get('status')
    result={**deterministic_assessment,'model_status':status}
    if status!='ok':
        if status not in ('not_run','failed','budget_exhausted'):
            raise AnalysisError('invalid_model_status')
        return result
    if response_receipt.get('model')!=jev_question['model']:
        raise AnalysisError('model_revision_mismatch')
    scores=response_receipt.get('scores',{})
    if set(scores)!={'same','different'} or any(type(v) not in (int,float) or not 0<=v<=1 for v in scores.values()):
        raise AnalysisError('invalid_model_scores')
    same,different=scores['same'],scores['different']
    result['scores']=scores
    if same>=accept and different<=opposing and not result['veto_same']:
        result.update(verdict='same',reasons=['semantic_support_shadow_only'])
    elif different>=accept and same<=opposing:
        result.update(verdict='different',reasons=['semantic_difference_shadow_only'])
    return result


def reconcile(query_version,assessments,relation):
    """Explicit, frozen assessments only. No recency selection or transitive merge."""
    if relation not in RELATIONS:
        raise AnalysisError('invalid_reconciliation_relation')
    edges={}
    for a in assessments:
        if set(a)!={'left','right','artifact','output_digest','value'} or a['left']>=a['right'] or digest(a['value'])!=a['output_digest'] or a['value'].get('relation')!=relation:
            raise AnalysisError('invalid_reconciliation_input')
        pair=(a['left'],a['right'])
        if pair in edges or a['value']['verdict'] not in ('same','different','unresolved'):
            raise AnalysisError('ambiguous_reconciliation_input')
        edges[pair]=a['value']['verdict']
    # Shadow component containing the anchor; outside assessments remain inspectable.
    proposed={query_version}
    while True:
        extension={v for pair,verdict in edges.items() if verdict=='same' and proposed.intersection(pair) for v in pair}
        if extension<=proposed:
            break
        proposed|=extension
    if len(proposed)>200:
        raise AnalysisError('reconciliation_component_limit')
    from itertools import combinations
    missing=[];conflicts=[]
    for pair in combinations(sorted(proposed),2):
        verdict=edges.get(pair)
        if verdict=='different':
            conflicts.append(list(pair))
        elif verdict!='same':
            missing.append(list(pair))
    return {'relation':relation,'query':query_version,'proposed_members':sorted(proposed),
            'conflicts':conflicts,'unconfirmed_pairs':missing,
            'status':'disputed' if conflicts else 'review' if missing else 'supported_shadow_group' if len(proposed)>1 else 'unresolved',
            'assessment_refs':[a['artifact'] for a in assessments]}
