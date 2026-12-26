"""Track T results: audit of the M4 comparison, stronger baselines, label sensitivity, uncertainty and abstention. Prints counts only."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys

import numpy as np

import common as C
import intake
import review

sys.path.insert(0, str(Path(__file__).parents[2] / 'm4' / 'er'))
import labels as L          # noqa: E402

HELD = ('employer', 'later', 'employer_and_later')


def tally(rows, arm):
    c = Counter((r['label'], r['arms'][arm]) for r in rows)
    ok, wrong = c['same', 'same'] + c['different', 'different'], c['same', 'different'] + c['different', 'same']
    return {'n': len(rows), 'same_found': c['same', 'same'], 'false_same': c['different', 'same'], 'different_found': c['different', 'different'],
            'false_different': c['same', 'different'], 'undecided': len(rows) - ok - wrong, 'correct': round(ok / len(rows), 3)}


def share(arm):
    return lambda rows: sum(r['arms'][arm] == r['label'] for r in rows) / len(rows) if rows else None


def gap(a, b):
    return lambda rows: sum((r['arms'][a] == r['label']) - (r['arms'][b] == r['label']) for r in rows) / len(rows) if rows else None


def auc(rows, score):
    s, d = (np.array([r['scores'][score] for r in rows if r['label'] == v]) for v in ('same', 'different'))
    return float(((s[:, None] > d) + .5 * (s[:, None] == d)).mean()) if s.size and d.size else None


def safe_recall(rows, score):
    """Share of same pairs scored above every different pair: what could be accepted with no false match on this sample."""
    top = max((r['scores'][score] for r in rows if r['label'] == 'different'), default=None)
    s = [r['scores'][score] for r in rows if r['label'] == 'same']
    return None if top is None or not s else sum(x > top for x in s) / len(s)


def utility(rows, arm, cost):
    """+1 correct, 0 undecided, -2 wrong separation, -cost false match, per pair."""
    c = Counter((r['label'], r['arms'][arm]) for r in rows)
    return (c['same', 'same'] + c['different', 'different'] - 2 * c['same', 'different'] - cost * c['different', 'same']) / len(rows)


def threshold(rows, score):
    """One cut chosen on development pairs only; the middle of the best range."""
    grid = sorted({r['scores'][score] for r in rows})
    value = lambda t: sum((r['scores'][score] >= t) == (r['label'] == 'same') for r in rows)
    best = max(map(value, grid))
    good = [t for t in grid if value(t) == best]
    return good[len(good) // 2]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--m4', type=Path, required=True)
    p.add_argument('--scores', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    os.umask(0o077)
    pair = lambda x: tuple(sorted((x['left'], x['right'])))
    m4 = {pair(x): x for x in C.read(a.m4 / 'labels.final.json')}
    second = {pair(x): x for x in C.read(a.data / 'labels_t.json')}
    runs = [{tuple(r['pair'][:2]): r for r in C.read(a.m4 / 'jev' / f'run{i}.json')['rows']} for i in (1, 2, 3)]
    rec = {r['version']: r for r in C.read(a.m4 / 'records.json')}
    scored = C.read(a.scores)
    rows = []
    for x in scored['rows']:
        k = pair(x)
        l, r = rec[k[0]], rec[k[1]]
        jev = [run[k]['receipt']['scores'] for run in runs]
        company = C.norm(l['company']) == C.norm(r['company'])
        wl, wr = L.role_words(l['title']), L.role_words(r['title'])
        title = company and (wl <= wr or wr <= wl) and intake.compare(l['title'], r['title']) != 'different'
        arms = {'title_rule': 'same' if title else 'different', 'strict_rules': runs[0][k]['verdicts']['rules'], 'm4_similarity': runs[0][k]['verdicts']['similarity'],
                'jev_m4_policy': runs[0][k]['verdicts']['jev_all']}
        for n in ('logistic', 'boosting'):
            s, b = x[n], scored['bands'][n]
            arms[n] = 'different' if not company else 'same' if s >= .5 else 'different'
            arms[n + '_band'] = 'different' if not company or s <= b['lo'] else 'same' if s >= b['hi'] else 'unresolved'
        rows.append({'pair': k, 'split': x['split'], 'stratum': x['stratum'], 'employer': x['employer'], 'same_key': l['key'] == r['key'], 'arms': arms,
                     'scores': {'jev': sum(j['same'] for j in jev) / 3, 'm4_similarity': runs[0][k]['similarity'], 'title': x['features'][0] if company else 0.,
                                **{n: x[n] if company else 0. for n in ('logistic', 'boosting', 'minilm') if n in x}}})
    dev = [dict(r, label=m4[r['pair']]['label']) for r in rows if r['split'] == 'development' and m4[r['pair']]['label'] != 'unresolved']
    cuts = {s: threshold(dev, s) for s in ('jev', 'logistic', 'boosting', 'minilm', 'title', 'm4_similarity') if s in rows[0]['scores']}
    for r in rows:
        for s, t in cuts.items():
            r['arms'][s + '_dev_cut'] = 'same' if r['scores'][s] >= t else 'different'
        r['arms']['jev_or_logistic_agree'] = r['arms']['jev_dev_cut'] if r['arms']['jev_dev_cut'] == r['arms']['logistic_dev_cut'] else 'unresolved'
    held = [r for r in rows if r['split'] in HELD]
    views = {}
    for name, label in (('m4', lambda k: m4[k]['label']), ('second_pass', lambda k: review.opportunity(second[k])),
                        ('second_pass_place_matters', lambda k: review.opportunity(second[k], True)),
                        ('both_passes', lambda k: m4[k]['label'] if m4[k]['label'] == review.opportunity(second[k]) else 'unresolved')):
        views[name] = [dict(r, label=label(r['pair'])) for r in held if label(r['pair']) != 'unresolved']
    arms = [x for x in rows[0]['arms']]
    out = {'development_pairs': len(dev), 'development_cuts': {k: round(v, 4) for k, v in cuts.items()}, 'views': {}}
    for name, v in views.items():
        by = C.group(v, lambda r: r['employer'])
        out['views'][name] = {'pairs': len(v), 'labels': dict(Counter(r['label'] for r in v)), 'arms': {x: tally(v, x) for x in arms},
                              'auc': {s: C.bootstrap(by, lambda q, s=s: auc(q, s), 400) for s in rows[0]['scores']},
                              'recall_without_false_match': {s: round(safe_recall(v, s), 3) for s in rows[0]['scores']}}
    main_view = views['m4']
    by = C.group(main_view, lambda r: r['employer'])
    out['clustered'] = {x: C.bootstrap(by, share(x)) for x in ('jev_m4_policy', 'jev_dev_cut', 'minilm_dev_cut', 'm4_similarity', 'title_rule', 'logistic_dev_cut', 'boosting_dev_cut')}
    out['clustered_gaps'] = {f'{x} minus {y}': C.bootstrap(by, gap(x, y)) for x, y in (
        ('jev_m4_policy', 'm4_similarity'), ('jev_m4_policy', 'title_rule'), ('jev_dev_cut', 'title_rule'), ('jev_dev_cut', 'logistic_dev_cut'), ('jev_dev_cut', 'boosting_dev_cut'), ('jev_dev_cut', 'minilm_dev_cut'), ('minilm_dev_cut', 'title_rule'))}
    macro = lambda x: round(sum(share(x)(v) for v in by.values()) / len(by), 3)
    out['each_employer_equal'] = {x: macro(x) for x in ('jev_m4_policy', 'jev_dev_cut', 'm4_similarity', 'title_rule', 'logistic_dev_cut')}
    out['without_largest_employer'] = {x: tally([r for r in main_view if r['employer'] != max(by, key=lambda e: len(by[e]))], x)['correct'] for x in arms}
    out['utility_by_false_match_cost'] = {x: {c: round(utility(main_view, x, c), 3) for c in (1, 4, 10, 25)} for x in arms}
    out['m4_label_basis'] = {b: {x: tally([r for r in main_view if (m4[r['pair']]['basis'] == 'adjudicated') == (b == 'reviewed')], x)['correct'] for x in arms} for b in ('reviewed', 'automatic')}
    out['agreement'] = {'place_ignored': review.kappa([(m4[k]['label'], review.opportunity(second[k])) for k in second]),
                        'place_matters': review.kappa([(m4[k]['label'], review.opportunity(second[k], True)) for k in second])}
    c = Counter()
    for r in held:
        if m4[r['pair']]['label'] != review.opportunity(second[r['pair']]):
            c['same record' if r['same_key'] else 'separate records'] += 1
    out['agreement']['disagreements'] = dict(c)
    out['jev_errors_at_dev_cut'] = dict(Counter(f"{r['label']}:{r['stratum']}" for r in main_view if r['arms']['jev_dev_cut'] != r['label']))
    out['training'], out['cost'] = {k: v for k, v in scored['training'].items() if k != 'by_employer'}, scored['cost']
    C.write(a.out, out)


if __name__ == '__main__':
    main()
