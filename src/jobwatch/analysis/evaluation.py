"""Offline evaluation utilities; no provider calls and no new retrieval stack."""
from collections import Counter
from copy import deepcopy
from math import log2
from . import runtime
from .common import AnalysisError
from .retained import source_from_row


class MemoryArtifacts:
    """Per-record scratch only. Hamilton executes the same graph as persistence."""
    def __init__(self):
        self.rows = {}

    def lookup(self, meta):
        return deepcopy(self.rows.get(meta['id']))

    def save(self, meta, result, kwargs):
        self.rows[meta['id']] = deepcopy(result)
        return 'executed'

    def failure(self, meta, reason):
        pass  # runtime reports failure separately


def evaluate_record(row):
    source = source_from_row(row)
    result = runtime.run(MemoryArtifacts(), source)
    families = {}
    for family in ('qualification', 'timing'):
        envelope = result['results'].get(family)
        if envelope is None:
            families[family] = {'status':'failed','published':[],'review':[],'unresolved':[]}
            continue
        families[family] = {
            'status':envelope['status'],
            'published':[c for c in envelope['candidates'] if not c['review_reasons']],
            'review':[c for c in envelope['candidates'] if c['review_reasons']],
            'unresolved':envelope['unresolved'],
        }
    return {'version_id':str(row['id']),'evidence_sha256':row['evidence_sha256'],
            'provider':row['provider'],'origin':row['origin'],'families':families,
            'failures':result['failures']}


def claim_key(family, detail):
    if family == 'qualification':
        return (detail['modality'], detail['classification_code'])
    if family == 'timing':
        return (detail['kind'], detail['precision_label'], detail['normalised_value'])
    raise ValueError('unknown claim family')


def extraction_summary(results, labels=()):
    """Gold is independent, complete per labelled *family*, exact version+digest.

    Missing families are unjudged, not negatives. Duplicate claims collapse
    for semantic recall; evidence support is separately inspected at span level.
    """
    index = {(r['version_id'],r['evidence_sha256']):r for r in results}
    if len(index)!=len(results):
        raise ValueError('duplicate frozen version')
    gold = {}
    for item in labels:
        key = (item['version_id'],item['evidence_sha256'])
        if key not in index or key in gold:
            raise ValueError('label outside frozen results or duplicate label')
        gold[key] = item['families']
    output={}
    for family in ('qualification','timing'):
        counts=Counter()
        for key,result in index.items():
            f=result['families'][family]
            counts['records']+=1
            counts['status_'+f['status']]+=1
            for name in ('published','review','unresolved'):
                counts[name]+=len(f[name])
            if family not in gold.get(key,{}):
                continue
            # null is an explicitly unadjudicated or incomplete reference.
            expected=gold[key][family]
            if expected is None:
                continue
            counts['judged']+=1
            truth={tuple(x) for x in expected}
            predicted={claim_key(family,c['detail']) for c in f['published']}
            counts['tp']+=len(truth & predicted)
            counts['fp']+=len(predicted - truth)
            counts['fn']+=len(truth - predicted)
        tp,fp,fn=(counts[k] for k in ('tp','fp','fn'))
        output[family]={**counts,'precision':tp/(tp+fp) if tp+fp else None,
                        'recall':tp/(tp+fn) if tp+fn else None}
    return output


def rank_metrics(ranked, qrels, k=10):
    """Standard graded nDCG and pooled recall, not estimated corpus recall.

    qrels maps immutable version IDs to grades 0/1/2, or null if unjudged.
    No score when any pooled or returned top-k item is unjudged; include coverage and
    number returned so a partial ranking never silently looks complete.
    """
    if type(k) is not int or k<1 or len(set(ranked))!=len(ranked):
        raise ValueError('invalid ranking or cutoff')
    if any(g is not None and (type(g) is not int or g not in (0,1,2)) for g in qrels.values()):
        raise ValueError('invalid relevance grade')
    top=ranked[:k]
    judged=sum(qrels.get(x) is not None for x in top)
    positive=sum(g in (1,2) for g in qrels.values())
    ideal=sorted((g for g in qrels.values() if g is not None),reverse=True)[:k]
    dcg=lambda grades: sum((2**g-1)/log2(i+2) for i,g in enumerate(grades))
    complete=(judged==len(top))
    pool_judged=sum(g is not None for g in qrels.values())
    complete=complete and pool_judged==len(qrels)
    actual=[qrels[x] for x in top] if complete else []
    return {'k':k,'returned':len(top),'judged':judged,'pool_positives':positive,'pool_size':len(qrels),'pool_judged':pool_judged,
            'ndcg':dcg(actual)/dcg(ideal) if complete and dcg(ideal) else None,
            'pooled_recall':sum(g>0 for g in actual)/positive if complete and positive else None}
