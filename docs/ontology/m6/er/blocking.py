"""Track P candidate generation: which postings at other providers reach the matcher at all? One route per process.

Queries are front-end postings; the population is every UK posting at every other provider, including unrelated employers.
Requisition numbers and URLs are never used by a route.
"""
import argparse
import json
import os
from pathlib import Path
import time

import numpy as np

import common as C

ROUTES = ('employer_then_title', 'reviewed_employer_then_title', 'title_grams', 'record_grams', 'record_words', 'minilm')
DEPTH = 50


def text(r, route):
    return C.norm(r['title']) if route == 'title_grams' else ' | '.join(C.norm(r[k]) for k in ('company', 'title', 'location'))


def top(scores, ids, k):
    """Best k of one row; ties broken by position, which is a content hash."""
    if ids.size > k:
        keep = np.argpartition(-scores, k - 1)[:k]
        scores, ids = scores[keep], ids[keep]
    o = np.lexsort((ids, -scores))
    return ids[o], scores[o]


def vector_route(route, queries, population, k):
    from sklearn.feature_extraction.text import TfidfVectorizer
    v = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 3), sublinear_tf=True, max_df=.25, dtype=np.float32) if route != 'record_words' else \
        TfidfVectorizer(token_pattern=r'[^\s|]+', sublinear_tf=True, max_df=.25, dtype=np.float32)
    start = time.perf_counter()
    M = v.fit_transform([text(r, route) for r in population]).T.tocsr()
    Q = v.transform([text(r, route) for r in queries])
    built, out = time.perf_counter() - start, []
    for i in range(0, Q.shape[0], 256):
        S = (Q[i:i + 256] @ M).tocsr()
        out += [top(S.data[a:b], S.indices[a:b], k) for a, b in zip(S.indptr, S.indptr[1:])]
    return out, built, time.perf_counter() - start - built, (M.data.nbytes + M.indices.nbytes) / 2 ** 20


def dense_route(queries, population, at, vectors, k):
    start = time.perf_counter()
    V = np.load(vectors, mmap_mode='r')
    M = np.asarray(V[[at[r['id']] for r in population]], 'float32')
    built, out = time.perf_counter() - start, []
    for i in range(0, len(queries), 128):
        S = np.asarray(V[[at[r['id']] for r in queries[i:i + 128]]], 'float32') @ M.T
        out += [top(row, np.arange(row.size), k) for row in S]
    return out, built, time.perf_counter() - start - built, M.nbytes / 2 ** 20


def employer_route(queries, population, k, links=()):
    """The obvious baseline: exact normalised employer name, then title similarity.

    With `links`, names joined by accepted employer links count as one employer. Those links come from the same shared requisitions
    as the labels, so that variant is an upper bound on what reviewed employer links could buy, not a result.
    """
    start, by, parent = time.perf_counter(), {}, {}

    def employer(name):
        x = C.norm(name)
        while parent.get(x, x) != x:
            x = parent[x]
        return x
    for x in links:
        a, b = employer(x['left']), employer(x['right'])
        parent[b] = a
    for i, r in enumerate(population):
        by.setdefault(employer(r['company']), []).append((i, C.grams(C.norm(r['title']))))
    built, out = time.perf_counter() - start, []
    for r in queries:
        g = C.grams(C.norm(r['title']))
        rows = by.get(employer(r['company']), [])
        out.append(top(np.array([C.jaccard(g, x) for _, x in rows]), np.array([i for i, _ in rows], int), k) if rows else (np.array([], int), np.array([])))
    return out, built, time.perf_counter() - start - built, 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--route', choices=ROUTES, required=True)
    p.add_argument('--vectors', type=Path)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    os.umask(0o077)
    rows = C.read(a.data / 'postings.json')
    at = {r['id']: i for i, r in enumerate(rows)}
    asked = C.read(a.data / 'p_queries.json')
    front = rows[at[asked[0]['query']]]['ats']
    population = [r for r in rows if r['ats'] != front]
    queries = [rows[at[q['query']]] for q in asked]
    with C.Meter() as m:
        links = [x for x in C.read(a.data / 'e_links.json') if x['accepted']] if a.route.startswith('reviewed') else ()
        found, built, searched, size = (employer_route(queries, population, DEPTH, links) if a.route.endswith('employer_then_title') else
                                        dense_route(queries, population, at, a.vectors, DEPTH) if a.route == 'minilm' else
                                        vector_route(a.route, queries, population, DEPTH))
    ids = [r['id'] for r in population]
    cost = {'population': len(population), 'queries': len(queries), 'build_s': round(built, 2), 'ms_per_query': round(1000 * searched / len(queries), 2), 'index_mb': round(size, 1), **m.value}
    C.write(a.out, {'route': a.route, 'cost': cost, 'found': {q['query']: [[ids[i], round(float(s), 4)] for i, s in zip(*f)] for q, f in zip(asked, found)}})
    print(json.dumps({'route': a.route, **cost}))


if __name__ == '__main__':
    main()
