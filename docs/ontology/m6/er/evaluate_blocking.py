"""Track P candidate generation: recall at K per route and per union, never mixed with matcher precision."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import unquote, urlsplit

import common as C

KS = (1, 3, 5, 10, 20, 50)
UNIONS = {'employer+record_words': ('employer_then_title', 'record_words'), 'title+record_grams': ('title_grams', 'record_grams'), 'record_grams+minilm': ('record_grams', 'minilm'),
          'employer+record_grams+minilm': ('employer_then_title', 'record_grams', 'minilm')}


def fuse(lists, k):
    """Reciprocal-rank fusion, so a union can be compared at the same candidate budget."""
    s = defaultdict(float)
    for ids in lists:
        for n, i in enumerate(ids, 1):
            s[i] += 1 / (60 + n)
    return sorted(s, key=lambda i: (-s[i], i))[:k]


def place_in_url(r):
    """Workday puts a place in the path, apart from the requisition. Used only to bound what place could decide, never as a feature."""
    m = re.search(r'/job/([^/]+)/[^/]+$', urlsplit(r['url']).path) if r['ats'] == 'workday' else None
    return C.norm(unquote(m[1])) if m else ''


def rivals(rows, asked):
    """Vacancies at the counterpart's employer with the query's exact title: how many are there, and could place tell them apart?"""
    by, back, c = {r['id']: r for r in rows}, defaultdict(list), Counter()
    for r in rows:
        back[r['ats'], C.norm(r['company']), C.norm(r['title'])].append(r)
    for q in asked:
        t = by[q['targets'][0]]
        same = back[t['ats'], C.norm(t['company']), C.norm(by[q['query']]['title'])]
        if len(same) < 2:
            c['one_or_none'] += 1
            continue
        places = {place_in_url(r) or C.norm(r['location']) for r in same}
        c['several'] += 1
        c['several_place_unknown' if places == {''} else 'several_all_at_one_place' if len(places) == 1 else 'several_at_different_places'] += 1
        mine = set(C.norm(by[q['query']]['location']).split())
        c['several_query_place_missing_from_extract'] += not mine
        if mine and all(place_in_url(r) for r in same):              # untuned tie-break: most shared place words, only where both sides state one
            fit = [len(mine & set(place_in_url(r).split())) for r in same]
            best = [r['id'] for r, n in zip(same, fit) if n == max(fit)]
            c['place_tie_break_tried'] += 1
            c['place_tie_break_' + ('still_tied' if len(best) > 1 else 'right' if best[0] in q['targets'] else 'wrong')] += 1
    return dict(c)


def m4_retrieval(rows, queries, sizes=(500, 1000, 2500, 5000), asked=8):
    """The shipped C5/M4 function on samples that always contain the counterpart: time per query, and a flattering recall."""
    from jobwatch.resolution import matching as M
    by = {r['id']: r for r in rows}

    def view(r):
        return M.compact({'version': r['id'], 'key': r['id'], 'cross_site_key': '', 'company': r['company'], 'title': r['title'], 'location': r['location'], 'url': '',
                          'application_url': '', 'description': '', 'description_truncated': False, 'origin': r['ats'], 'evidence_digest': '0' * 64, 'artifacts': []})
    qs = [q for q in sorted(queries, key=lambda q: C.order('m4', q['query'])) if q['targets']][:asked]
    pool = sorted((r['id'] for r in rows if r['ats'] != by[qs[0]['query']]['ats']), key=lambda i: C.order('pool', i))
    out = {}
    for n in sizes:
        views = {i: view(by[i]) for i in pool[:n]}
        hit, took = 0, []
        for q in qs:
            people = {**dict(list(views.items())[:n - len(q['targets'])]), **{t: view(by[t]) for t in q['targets']}}
            start = time.perf_counter()
            got = M.candidates(view(by[q['query']]), list(people.values()), M.BLOCK_POLICY)
            took.append(time.perf_counter() - start)
            hit += bool(set(q['targets']) & {x['version'] for x in got['selected']})
        out[str(n)] = {'queries': len(qs), 'counterpart_found': hit, 'seconds_per_query': round(sum(took) / len(took), 3)}
    try:
        M.candidates(view(by[qs[0]['query']]), [view(by[i]) for i in pool[:5001]], M.BLOCK_POLICY)
        out['5001'] = 'accepted'
    except M.AnalysisError as e:
        out['5001'] = str(e)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--routes', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    os.umask(0o077)
    rows = C.read(a.data / 'postings.json')
    by = {r['id']: r for r in rows}
    queries = C.read(a.data / 'p_queries.json')
    runs = {f.stem: C.read(f) for f in sorted(a.routes.glob('*.json'))}
    found = {n: {q: [i for i, _ in v] for q, v in r['found'].items()} for n, r in runs.items()}
    for n, parts in UNIONS.items():
        if all(x in found for x in parts):
            found[n] = {q['query']: fuse([found[x][q['query']] for x in parts], max(KS)) for q in queries}
    asked = [q for q in queries if q['targets']]
    same = lambda q: any(C.norm(by[q['query']]['company']) == C.norm(by[t]['company']) for t in q['targets'])
    styled = lambda q: any(C.core(by[q['query']]['company']) == C.core(by[t]['company']) for t in q['targets'])
    views = {'all': asked, 'same_employer_name': [q for q in asked if same(q)], 'other_employer_name': [q for q in asked if not same(q)],
             'other_name_beyond_legal_suffix': [q for q in asked if not styled(q)]}
    hit = lambda n, q, k: bool(set(q['targets']) & set(found[n][q['query']][:k]))
    twin = lambda q, i: C.norm(by[i]['title']) == C.norm(by[q['query']]['title']) and C.norm(by[i]['company']) in {C.norm(by[t]['company']) for t in q['targets']}
    out = {'queries': {k: {'queries': len(v), 'recruiters': len({q['recruiter'] for q in v})} for k, v in views.items()}, 'routes': {}}
    for n in found:
        units = {k: {u: [hit(n, q, 20) for q in x] for u, x in C.group(v, lambda q: q['recruiter']).items()} for k, v in views.items()}
        out['routes'][n] = {'recall': {k: {str(d): round(sum(hit(n, q, d) for q in v) / len(v), 4) if v else None for d in KS} for k, v in views.items()},
                            'recall_at_20_ci': {k: C.bootstrap(u, lambda x: sum(x) / len(x) if x else None, 1000) for k, u in units.items()},
                            'recall_at_20_each_recruiter_equal': round(sum(sum(u) / len(u) for u in units['all'].values()) / len(units['all']), 4),
                            'same_title_and_employer_at_20': round(sum(any(i in q['targets'] or twin(q, i) for i in found[n][q['query']][:20]) for q in asked) / len(asked), 4),
                            'cost': runs[n]['cost'] if n in runs else None}
    out['same_title_rivals'] = rivals(rows, asked)
    out['m4_retrieval'] = m4_retrieval(rows, queries)
    C.write(a.out, out)
    for n, r in out['routes'].items():
        print(n, r['recall']['all'], 'other name', r['recall']['other_name_beyond_legal_suffix']['20'], r['recall_at_20_ci']['all'], 'macro', r['recall_at_20_each_recruiter_equal'], 'twin', r['same_title_and_employer_at_20'])
    print(out['queries'], out['same_title_rivals'], out['m4_retrieval'])


if __name__ == '__main__':
    main()
