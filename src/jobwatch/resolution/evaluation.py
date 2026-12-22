"""Paired evaluation. Labels are never inputs to blocking, rules or Jev."""
from collections import Counter
from jobwatch.analysis.common import AnalysisError,digest
from . import matching,runtime


class MemoryStore:
    """Offline harness only. Same Hamilton adapter as the PostgreSQL path."""
    def __init__(self):
        self.rows={}
        self.failures=[]
    def lookup(self,meta):
        row=self.rows.get(meta['id'])
        if row:
            if row[0]!=meta:
                raise AnalysisError('invocation_collision')
            return row[1]
    def save(self,meta,value,kwargs):
        self.rows[meta['id']]=(meta,value)
        return 'executed'
    def failure(self,meta,reason):
        self.failures.append((meta,reason))


def pair_key(left,right,relation):
    if left==right or relation not in matching.RELATIONS:
        raise AnalysisError('invalid_pair_relation')
    return (*sorted((left,right)),relation)


def freeze(records,queries,*,block_policy=None,relations=('opportunity',)):
    scope={r['version']:matching.validate_record(r) for r in records}
    if len(scope)!=len(records) or not queries or len(set(queries))!=len(queries) or not set(queries)<=scope.keys():
        raise AnalysisError('invalid_evaluation_scope')
    if not relations or not set(relations)<=set(matching.RELATIONS):
        raise AnalysisError('invalid_evaluation_relations')
    store=MemoryStore()
    pool=sorted(scope)
    sets=[]
    pairs=set()
    for q in sorted(queries):
        result,events=runtime.generate(store,scope[q],[scope[v] for v in pool if v!=q],block_policy=block_policy)
        sets.append({'artifact':events[-1]['id'],'result':result})
        for r in result['selected']:
            pairs.update(pair_key(q,r['version'],rel) for rel in relations)
    body={'records':{v:digest(scope[v]) for v in pool},'queries':sorted(queries),
          'relations':sorted(set(relations)),'candidate_sets':sets,'pairs':[list(p) for p in sorted(pairs)]}
    return {**body,'digest':digest(body)}


def validate_freeze(frozen,records):
    if digest({k:v for k,v in frozen.items() if k!='digest'})!=frozen['digest']:
        raise AnalysisError('modified_candidate_freeze')
    scope={r['version']:matching.validate_record(r) for r in records}
    if len(scope)!=len(records) or {k:digest(v) for k,v in scope.items()}!=frozen['records']:
        raise AnalysisError('changed_frozen_evidence')
    pairs=[tuple(p) for p in frozen['pairs']]
    expected={pair_key(s['result']['query'],v['version'],rel)
              for s in frozen['candidate_sets'] for v in s['result']['selected'] for rel in frozen['relations']}
    if pairs!=sorted(expected):
        raise AnalysisError('inconsistent_frozen_pairs')
    return scope,pairs


def metrics(pairs,predictions,labels):
    counts=Counter((labels[p],predictions[p]) for p in pairs if p in labels and labels[p]!='unresolved')
    tp,fp=counts['same','same'],counts['different','same']
    fn=counts['same','different']+counts['same','unresolved']
    total=sum(counts.values())
    return {'pairs':len(pairs),'labelled_binary':total,'unlabelled_or_unresolved_reference':len(pairs)-total,
            'predicted':dict(Counter(predictions.values())),'true_positive':tp,'false_positive':fp,
            'precision':tp/(tp+fp) if tp+fp else None,'recall_within_candidates':tp/(tp+fn) if tp+fn else None,
            'abstention_on_labelled':sum(n for (a,b),n in counts.items() if b=='unresolved')/total if total else None,
            'confusion':{a+':'+b:n for (a,b),n in sorted(counts.items())}}


def compare(frozen,records,reference,*,model_config,receipt_provider=None,threshold_policy=None):
    scope,pairs=validate_freeze(frozen,records)
    labels={}
    for row in reference:
        p=pair_key(row['left'],row['right'],row['relation'])
        if p in labels or not set(p[:2])<=scope.keys() or row['label'] not in ('same','different','unresolved'):
            raise AnalysisError('invalid_or_duplicate_reference_label')
        labels[p]=row['label']
    store=MemoryStore()
    base,hybrid={},{}
    receipt_rows=[]
    comparison_rows=[]
    for p in pairs:
        left,right,rel=p
        l,r=scope[left],scope[right]
        a,_=runtime.pair(store,l,r,rel)
        q,_=runtime.pair(store,l,r,rel,target='jev_question',model_config=model_config)
        if a['verdict']!='unresolved':
            receipt={'status':'not_needed'}
        elif receipt_provider is None:
            receipt={'status':'not_run','request_digest':digest(q)}
        else:
            receipt=receipt_provider(q)
        b,_=runtime.pair(store,l,r,rel,target='hybrid_assessment',model_config=model_config,
                         response_receipt=receipt,threshold_policy=threshold_policy)
        base[p],hybrid[p]=a['verdict'],b['verdict']
        receipt_rows.append(receipt)
        comparison_rows.append({'pair':list(p),'rules':a,'hybrid':b,'receipt':receipt})
    selected=set(pairs)
    relations=set(frozen['relations']);queries=set(frozen['queries'])
    positives={p for p,lab in labels.items() if lab=='same' and p[2] in relations and set(p[:2])&queries}
    # Candidate recall is measurable only against independently enumerated positives.
    candidate_hits=len(positives&selected)
    def overall(pred):
        return sum(pred.get(p)=='same' for p in positives)/len(positives) if positives else None
    def paired(pred):
        return {**metrics(pairs,pred,labels),'end_to_end_recall_on_reference_positives':overall(pred)}
    per_relation={}
    for rel in sorted(relations):
        subset=[p for p in pairs if p[2]==rel]
        ref_positives={p for p in positives if p[2]==rel}
        per_relation[rel]={'candidate_reference_positives':len(ref_positives),
            'candidate_hits':len(ref_positives&selected),
            'rules':metrics(subset,{p:base[p] for p in subset},labels),
            'hybrid':metrics(subset,{p:hybrid[p] for p in subset},labels)}
    costs=[r.get('usage',{}).get('cost') for r in receipt_rows if r['status']=='ok']
    reported=[v for v in costs if type(v) in (int,float)]
    timings=[r['seconds'] for r in receipt_rows if 'seconds' in r]
    squared=[]
    for p,row in zip(pairs,comparison_rows,strict=True):
        receipt=row['receipt']
        if receipt.get('status')=='ok' and labels.get(p) in ('same','different'):
            squared.append((receipt['scores']['same']-(labels[p]=='same'))**2)
    statuses=Counter(r['status'] for r in receipt_rows)
    return {'freeze_digest':frozen['digest'],'pair_digest':digest(frozen['pairs']),
            'reference_digest':digest(reference),'reference_positive_count':len(positives),
            'candidate_hits':candidate_hits,'candidate_recall_on_reference':candidate_hits/len(positives) if positives else None,
            'rules':paired(base),'hybrid':paired(hybrid),'model_statuses':dict(statuses),'all_required_model_responses_available':all(k in ('ok','not_needed') for k in statuses),
            'changed_verdicts':sum(base[p]!=hybrid[p] for p in pairs),'per_relation':per_relation,
            'model_diagnostics':{'actual_reported_cost_usd':sum(reported) if reported else None,
                'successful_receipts_with_reported_cost':len(reported),'successful_receipts':len(costs),
                'recorded_dispatch_seconds':sum(timings) if timings else None,
                'raw_same_score_mean_squared_error':sum(squared)/len(squared) if squared else None,
                'labelled_ambiguous_scores':len(squared)},
            'comparisons':comparison_rows}
