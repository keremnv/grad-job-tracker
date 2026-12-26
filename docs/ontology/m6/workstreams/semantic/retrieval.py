"""Competency benchmark: can an agent answer condition questions from stored claims, and what do search methods give it instead?

Universe: held-out adverts with frozen labels. Every method sees the same adverts. Prints counts only.
  claims      SQL over research_condition_state / research_condition_claims
  regex       the corrected regular expression, no stored claims
  classifier  MiniLM with logistic regression (valid for round two only)
  fts         every advert matching the full-text query, the best case for a search box
  bm25/minilm ranked search cut at the true number of answers, which a real agent would not know
"""
import argparse
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import baselines as b

SETS = {
    'refuses sponsorship': ('sponsor visa not available', lambda g: ('sponsorship', 'unavailable') in g),
    'offers sponsorship, fully or with conditions': ('visa sponsorship offered', lambda g: bool({('sponsorship', 'offered'), ('sponsorship', 'conditional')} & g)),
    'needs right to work, says nothing on sponsorship': ('right to work', lambda g: ('work_authorisation', 'required') in g and not any(k == 'sponsorship' for k, _ in g)),
    'needs or may need clearance': ('security clearance', lambda g: bool({('clearance', 'required'), ('clearance', 'unresolved')} & g)),
    'prefers clearance but does not require it': ('security clearance preferred', lambda g: ('clearance', 'preferred') in g and ('clearance', 'required') not in g),
    'needs a nationality or citizenship': ('citizen OR national OR passport', lambda g: ('citizenship', 'required') in g),
}


def prf(got, want):
    tp = len(got & want)
    return {'answers': len(want), 'returned': len(got), 'correct': tp}


def answer(g):
    """One listing, one question: does it sponsor visas?"""
    v = {x for k, x in g if k == 'sponsorship'}
    return 'not stated' if not v else ('mixed' if len(v) > 1 else v.pop())


def latency(dsn, version_id):
    """Whole-corpus medians. One run to warm, then up to five or four seconds' worth."""
    import psycopg
    from psycopg.rows import dict_row
    from jobwatch.postgres import research
    conn = psycopg.connect(dsn, row_factory=dict_row, autocommit=True)

    def timed(f):
        f()
        t = []
        while len(t) < 5 and sum(t) < 4:
            s = perf_counter(); f(); t.append(perf_counter() - s)
        return {'median_ms': round(sorted(t)[len(t) // 2] * 1000, 1), 'runs': len(t)}
    run = lambda sql: lambda: conn.execute(sql).fetchall()
    return {
        'claims: current refusals': timed(run("SELECT * FROM jobwatch.research_condition_claims WHERE is_current_version AND is_latest_interpretation AND kind='sponsorship' AND value='unavailable'")),
        'claims: state of one listing': timed(run(f"SELECT * FROM jobwatch.research_condition_state WHERE version_id='{version_id}'")),
        'claims: sponsorship state of every version': timed(run("SELECT state,count(*) FROM jobwatch.research_condition_state WHERE kind='sponsorship' GROUP BY 1")),
        **{f'search {m}': timed(lambda m=m: research.search(conn, 'visa sponsorship', method=m, limit=20)) for m in ('fts', 'bm25_prefiltered', 'bm25')}}


def main():
    import psycopg
    from psycopg.rows import dict_row
    from jobwatch.postgres import research
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('--dsn', required=True)
    p.add_argument('--splits', nargs='+', default=['round2'])
    p.add_argument('--model', type=Path, required=True)
    p.add_argument('--model-python', required=True)
    p.add_argument('--out', type=Path)
    p.add_argument('--latency', action='store_true', help='only time whole-corpus queries')
    a = p.parse_args()
    docs = [d for s in a.splits for d in json.loads((a.work / f'sample-{s}.json').read_text())]
    labels = {x['doc']: x['labels'] for s in a.splits for x in json.loads((a.work / f'labels-{s}.json').read_text())}
    ids = {d['doc']: d['version_id'] for d in docs}
    if a.latency:
        out = latency(a.dsn, next(iter(ids.values())))
        print(json.dumps(out, indent=1))
        if a.out:
            a.out.write_text(json.dumps(out, indent=1) + '\n')
        return
    gold = {d: {(x['kind'], x['value']) for x in labels[d]} for d in ids}
    conn = psycopg.connect(a.dsn, row_factory=dict_row, autocommit=True)
    claims, evidence = {d: set() for d in ids}, {d: [] for d in ids}
    back = {v: k for k, v in ids.items()}
    for r in conn.execute("""SELECT version_id::text AS v, kind, value, wording, scope_text, condition_text FROM jobwatch.research_condition_claims
                             WHERE is_latest_interpretation AND version_id = ANY(%s::uuid[])""", (list(back),)):
        claims[back[r['v']]].add((r['kind'], r['value']))
        evidence[back[r['v']]].append(r)
    unread = conn.execute("SELECT count(*) AS n FROM jobwatch.research_condition_state WHERE state='not_analysed' AND version_id = ANY(%s::uuid[])", (list(back),)).fetchone()['n']
    found = {'claims': claims, 'regex': {d['doc']: b.polarity_revised(d['text']) for d in docs}}
    clf = b.Classifier(a.work, a.model_python, a.model, ('dev', 'test'))
    if a.splits == ['round2']:
        found['classifier'] = clf.predict(docs)
    rows = conn.execute("""SELECT v.id AS version_id,v.posting_key,true AS is_current,v.origin,v.normalizer_version,v.observed_at AS version_observed_at,v.evidence_sha256,
        v.company,v.title,v.posting_url,v.location_text,v.department,v.team,v.description_text,p.status,p.verdict,p.last_seen_at,NULL AS last_success_at,
        false AS stale,NULL AS last_attempt_status,true AS absence_safe FROM jobwatch.posting_versions v JOIN jobwatch.postings p USING(posting_key)
        WHERE v.id = ANY(%s::uuid[]) ORDER BY v.posting_key""", (list(back),)).fetchall()
    parts = [(d['doc'], s) for d in docs for s in b.sentences(d['text'])]
    vectors = b.embed([s for _, s in parts], a.work, a.model_python, a.model)
    out = {'adverts': len(docs), 'employers': len({d['slug'] for d in docs}), 'not_analysed_rows': unread, 'set_questions': {}, 'listing_question': {}, 'evidence': {}}
    for name, (query, rule) in SETS.items():
        want = {d for d in ids if rule(gold[d])}
        res = {m: prf({d for d in ids if rule(f[d])}, want) for m, f in found.items()}
        hit = {back[str(r['id'])] for r in conn.execute("""SELECT id FROM jobwatch.posting_versions WHERE id = ANY(%s::uuid[])
            AND search_tsv @@ websearch_to_tsquery('english',%s)""", (list(back), query))}
        res['fts'] = prf(hit, want)
        ranked = research._build_lexical({'method': 'bm25', 'rows': [dict(r) for r in rows], 'extra_meta': {}, 'history': False, 'include_not_seen': False, 'limit': max(1, len(want))}, query)
        res['bm25'] = prf({back[str(i['version_id'])] for i in ranked['items']}, want)
        q = b.embed([name], a.work, a.model_python, a.model)[0]
        best = {}
        for (d, _), s in zip(parts, vectors @ q):
            best[d] = max(best.get(d, -1), s)
        res['minilm'] = prf(set(sorted(best, key=lambda d: -best[d])[:len(want)]), want)
        out['set_questions'][name] = res
    for m, f in found.items():
        right = sum(answer(f[d]) == answer(gold[d]) for d in ids)
        stated = [d for d in ids if answer(gold[d]) != 'not stated']
        out['listing_question'][m] = {'correct': right, 'of': len(ids), 'stated_correct': sum(answer(f[d]) == answer(gold[d]) for d in stated), 'stated': len(stated),
                                      'silent_given_an_answer': sum(answer(f[d]) != 'not stated' for d in ids if d not in stated)}
    # Evidence: does what the method hands over contain the labelled words, and how much must be read?
    said = [(d, x) for d in ids for x in labels[d]]
    text = {d['doc']: d['text'] for d in docs}
    norm = lambda s: ' '.join(s.split())
    query = {'sponsorship': 'visa sponsorship', 'work_authorisation': 'right to work', 'citizenship': 'citizen national', 'clearance': 'security clearance'}
    give = {'claims': lambda d, k: ' '.join(' '.join(filter(None, (r['wording'], r['scope_text'], r['condition_text']))) for r in evidence[d] if r['kind'] == k),
            'search snippet': lambda d, k: research.snippet(text[d], query[k]), 'whole advert': lambda d, k: text[d]}
    for m, f in give.items():
        got = [(norm(x['quote']) in norm(f(d, x['kind'])), len(f(d, x['kind']))) for d, x in said]
        out['evidence'][m] = {'labelled_statements': len(said), 'evidence_contains_it': sum(g for g, _ in got), 'mean_characters': round(np.mean([n for _, n in got]))}
    print(json.dumps(out, indent=1))
    if a.out:
        a.out.write_text(json.dumps(out, indent=1) + '\n')


if __name__ == '__main__':
    main()
