"""Track I: does a matcher know when two adverts are different rounds of one programme? Labels are blind typed reviews by one model family."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys

import common as C
import intake
import review

sys.path.insert(0, str(Path(__file__).parents[2] / 'm4' / 'er'))
import labels as L          # noqa: E402


def year_sets(a, b):
    """The M4 rule: compare the sets of years in the titles."""
    x, y = L.years(a['title']), L.years(b['title'])
    return 'unknown' if not x or not y else 'same' if x == y else 'different'


def parser(a, b):
    v = intake.compare(a['title'], b['title'])
    return 'unknown' if v == 'partial' else v


def role(a, b):
    x, y = C.norm(intake.strip(a['title'])).split(), C.norm(intake.strip(b['title'])).split()
    return 'same' if sorted(x) == sorted(y) else 'different' if C.jaccard(set(x), set(y)) < .8 else 'unknown'


def score(rows, predict, truth):
    c = Counter((truth(r), predict(r)) for r in rows)
    known = [k for k in c if k[0] != 'unknown' and k[0] != 'unresolved']
    n = sum(c[k] for k in known)
    decided = sum(c[k] for k in known if k[1] in ('same', 'different'))
    right = sum(c[k] for k in known if k[0] == k[1])
    return {'known_labels': n, 'decided': decided, 'correct': right, 'accuracy_when_decided': round(right / decided, 3) if decided else None, 'false_same': c['different', 'same'],
            'false_different': c['same', 'different'], 'decided_though_label_unknown': sum(v for k, v in c.items() if k[0] in ('unknown', 'unresolved') and k[1] in ('same', 'different'))}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    os.umask(0o077)
    rec = {r['id']: r for r in C.read(a.data / 'i_records.json')}
    lab = {(x['left'], x['right']): x for x in C.read(a.data / 'labels_i.json')}
    rows = [{**x, **{f'{k}_label': v for k, v in lab[x['left'], x['right']].items() if k in review.ANSWERS}, 'a': rec[x['left']], 'b': rec[x['right']],
             'typed': lab[x['left'], x['right']]} for x in C.read(a.data / 'i_pairs.json')]
    sim = lambda r: C.jaccard(C.grams(C.norm(r['a']['title'])), C.grams(C.norm(r['b']['title'])))
    dev = [r for r in rows if r['split'] == 'dev' and r['intake_label'] != 'unknown']
    cut = max(sorted({round(sim(r), 3) for r in dev}), key=lambda t: sum((sim(r) >= t) == (r['intake_label'] == 'same') for r in dev))
    arms = {'title_similarity': lambda r: 'same' if sim(r) >= cut else 'different', 'year_sets': lambda r: year_sets(r['a'], r['b']), 'cycle_parser': lambda r: parser(r['a'], r['b'])}
    joined = {'title_equal_only': lambda r: 'same' if C.norm(r['a']['title']) == C.norm(r['b']['title']) else 'different',
              'role_and_year_sets': lambda r: combine(role(r['a'], r['b']), year_sets(r['a'], r['b'])), 'role_and_cycle_parser': lambda r: combine(role(r['a'], r['b']), parser(r['a'], r['b']))}

    def combine(x, y):
        return 'different' if 'different' in (x, y) else 'same' if x == y == 'same' else 'unresolved'
    out = {'labels': {k: dict(Counter(r[f'{k}_label'] for r in rows)) for k in review.ANSWERS}, 'opportunity': dict(Counter(review.opportunity(r['typed']) for r in rows)),
           'opportunity_place_matters': dict(Counter(review.opportunity(r['typed'], True) for r in rows)), 'similarity_cut_from_dev': cut, 'intake': {}, 'opportunity_methods': {}}
    for s in ('dev', 'test'):
        part = [r for r in rows if r['split'] == s]
        by = C.group([r for r in part if r['intake_label'] != 'unknown'], lambda r: r['employer'])
        out['intake'][s] = {k: {**score(part, f, lambda r: r['intake_label']), 'correct_ci': C.bootstrap(by, lambda q, f=f: sum(f(r) == r['intake_label'] for r in q) / len(q) if q else None, 1000)} for k, f in arms.items()}
        out['opportunity_methods'][s] = {k: score(part, f, lambda r: review.opportunity(r['typed'])) for k, f in joined.items()}
    out['intake_by_stratum'] = {n: {k: score(v, f, lambda r: r['intake_label']) for k, f in arms.items()} for n, v in sorted(C.group(rows, lambda r: r['stratum']).items())}
    near = [r for r in rows if r['intake_label'] == 'different' and r['role_label'] == 'same']
    out['same_programme_other_intake'] = {'pairs': len(near), 'median_title_similarity': round(sorted(map(sim, near))[len(near) // 2], 3) if near else None}
    out['parser_errors'] = dict(Counter(f"{r['intake_label']} read as {arms['cycle_parser'](r)} ({r['stratum']})" for r in rows if r['intake_label'] != arms['cycle_parser'](r)))
    C.write(a.out, out)
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
