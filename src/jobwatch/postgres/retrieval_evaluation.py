"""Evaluate the existing search implementation on a frozen offline DB snapshot.

Run only on a separate restore using the ordinary read-only SQL role. No
model loading, provider requests, production changes or new ranking system.
"""
from time import perf_counter
from . import research
from .embeddings import DEFAULT
from jobwatch.analysis.evaluation import rank_metrics


def capture_pool(conn, task, *, query_vector=None, profile=DEFAULT, limit=20):
    """Generate a blind judgement pool and private arm rankings.

    Caller supplies a fresh idle connection to a restored snapshot. All arms
    see the same repeatable-read state; vectors must be supplied externally.
    Uncovered vector arms are explicitly unavailable, not scored as zero.
    """
    if not isinstance(task,dict) or set(task)!={'task_id','query','history','include_not_seen'}:
        raise ValueError('invalid retrieval task')
    if type(limit) is not int or not 1<=limit<=100:
        raise ValueError('invalid evaluation limit')
    rankings, unavailable, pool = {}, {}, {}
    with conn.transaction():
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        coverage=research.embedding_coverage(conn,history=task['history'],
                              include_not_seen=task['include_not_seen'],profile=profile)
        for method in ('fts','fts_symbol','bm25_prefiltered','bm25','vector','hybrid'):
            if method in ('vector','hybrid') and (query_vector is None or not coverage['available']
                                                  or not coverage['embedded_versions']):
                unavailable[method]='query_vector_or_embedding_coverage_unavailable'
                continue
            start=perf_counter()
            result=research.search(conn,task['query'],method=method,history=task['history'],
                    include_not_seen=task['include_not_seen'],limit=limit,query_vector=query_vector,
                    profile=profile,lexical_method='bm25_prefiltered')
            elapsed=perf_counter()-start
            ids=[]
            for item in result['items']:
                vid=str(item['version_id'])
                digest=item['evidence_sha256']
                if vid in pool and pool[vid]['evidence_sha256']!=digest:
                    raise ValueError('nonimmutable retrieval result')
                ids.append(vid)
                pool[vid]={'version_id':vid,'evidence_sha256':digest,'posting_key':item['posting_key'],
                           'grade':None}
            rankings[method]={'version_ids':ids,'elapsed_ms':round(elapsed*1000,1)}
    return {'task':dict(task),'rankings':rankings,'unavailable':unavailable,'embedding_coverage':coverage,
            'judgement_pool':[pool[k] for k in sorted(pool)]}


def score_pool(frozen, judged, *, k=10):
    """Join labels by exact frozen version and digest, not title or URL."""
    original={r['version_id']:r['evidence_sha256'] for r in frozen['judgement_pool']}
    grades={k:None for k in original}
    seen=set()
    for label in judged:
        vid=label['version_id']
        if vid in seen or vid not in original or original[vid]!=label['evidence_sha256']:
            raise ValueError('label outside frozen evidence or duplicate')
        grades[vid]=label['grade']
        seen.add(vid)
    return {name:rank_metrics(r['version_ids'],grades,k) for name,r in frozen['rankings'].items()}
