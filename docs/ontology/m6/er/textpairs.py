"""Track T: M4 text pairs. Trains classical matchers on provider evidence only, never on reviewed or model-written labels."""
import argparse
from collections import Counter, defaultdict
import itertools
import json
import os
from pathlib import Path
import pickle
import re
import sys

import numpy as np

import common as C
import intake

sys.path.insert(0, str(Path(__file__).parents[2] / 'm4' / 'er'))
import labels as L          # noqa: E402  the M4 label helpers (levels, places, role words)

CUTOFF = '2026-12-08'
TAG = re.compile(r'<[^>]*>')
FEATURES = ('title', 'title_contained', 'title_extra', 'level_conflict', 'cycle_conflict', 'place', 'place_missing', 'text', 'text_contained', 'sentences', 'company')


def prepare(r):
    plain = TAG.sub(' ', r['description'])
    words = C.norm(plain).split()
    return {'title': C.norm(r['title']), 'raw': r['title'], 'grams': C.grams(C.norm(r['title'])), 'role': L.role_words(r['title']), 'levels': L.levels(r['title']),
            'places': L.places(r['location']), 'company': C.norm(r['company']), 'shingles': set(zip(words, words[1:], words[2:])),
            'sentences': {C.norm(s) for s in re.split(r'(?<=[.!?:;])\s+|\n+', r['description']) if len(s) > 12}}


def features(a, b):
    x, y = a['role'], b['role']
    s, t = a['shingles'], b['shingles']
    u, v = a['sentences'], b['sentences']
    return [C.jaccard(a['grams'], b['grams']), float(bool(x and y) and (x <= y or y <= x)), float(len(x ^ y)),
            float(bool(a['levels'] or b['levels']) and a['levels'] != b['levels']), float(intake.compare(a['raw'], b['raw']) == 'different'),
            C.jaccard(a['places'], b['places']), float(not (a['places'] and b['places'])),
            2 * len(s & t) / (len(s) + len(t)) if s and t else 0., len(s & t) / min(len(s), len(t)) if s and t else 0.,
            len(u & v) / min(len(u), len(v)) if u and v else 0., float(a['company'] == b['company'])]


def weak_pairs(rows, held, barred, cap=150):
    """Positives: one native record edited, or one requisition and job on two records. Negatives: co-listed records whose native numbers,
    unit and title all differ, nearest titles first. Location variants and same-title records are left out: provider fields do not settle them."""
    pool = [r for r in rows if C.norm(r['company']) not in held and str(r['meta']['observed_at']) < CUTOFF and r['key'] not in barred]
    uses = Counter((r['meta']['board'], k, r['meta']['native'][k]) for r in pool if r['meta']['cur'] for k in ('requisition', 'job'))
    native = lambda r, k: r['meta']['native'][k] if uses[r['meta']['board'], k, r['meta']['native'][k]] <= 10 else None
    out = []
    for employer, group in sorted(C.group(pool, lambda r: C.norm(r['company'])).items()):
        pos, neg = [], []
        for _, h in sorted(C.group(group, lambda r: r['key']).items()):
            h.sort(key=lambda r: r['meta']['observed_at'])
            for a, b in zip(h, h[1:]):
                if a['meta']['native']['created'] and a['meta']['native']['created'] == b['meta']['native']['created'] and (a['title'], a['description']) != (b['title'], b['description']):
                    pos.append((a, b))
        latest = [max(h, key=lambda r: r['meta']['observed_at']) for h in C.group(group, lambda r: r['key']).values()]
        near = []
        for a, b in itertools.combinations(sorted(latest, key=lambda r: C.order('weak', r['version']))[:260], 2):
            same = lambda k: native(a, k) and native(a, k) == native(b, k)
            if same('requisition') and same('job'):
                pos.append((a, b))
            elif C.norm(a['title']) != C.norm(b['title']) and native(a, 'job') != native(b, 'job') and a['meta']['native']['unit'] != b['meta']['native']['unit'] \
                    and a['meta']['first_seen_at'] <= b['meta']['last_seen_at'] and b['meta']['first_seen_at'] <= a['meta']['last_seen_at']:
                near.append((C.jaccard(C.grams(C.norm(a['title'])), C.grams(C.norm(b['title']))), a['version'], a, b))
        near.sort(key=lambda x: (-x[0], x[1]))
        neg = [(a, b) for _, _, a, b in near[:cap // 2]] + [(a, b) for _, _, a, b in sorted(near[cap // 2:], key=lambda x: C.order('neg', x[1], x[3]['version']))[:cap // 2]]
        pos = sorted(pos, key=lambda x: C.order('pos', x[0]['version'], x[1]['version']))[:cap]
        out += [(a, b, 1, employer) for a, b in pos] + [(a, b, 0, employer) for a, b in neg]
    return out


def band(p, y, target=.98):
    """Widest decisive band on out-of-fold scores: accept at or above `hi`, reject at or below `lo`, abstain between."""
    hi = next((t for t in np.arange(.5, .9999, .005) if y[p >= t].size and y[p >= t].mean() >= target), .999)
    lo = next((t for t in np.arange(.5, .0001, -.005) if y[p <= t].size and 1 - y[p <= t].mean() >= target), .001)
    return float(lo), float(hi)


def fit(X, y, groups):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GroupKFold, cross_val_predict
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    size = Counter(zip(groups, y))
    w = np.array([1 / size[g, t] for g, t in zip(groups, y)])
    w *= len(w) / w.sum()
    models = {'logistic': (make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)), {'logisticregression__sample_weight': w}),
              'boosting': (HistGradientBoostingClassifier(max_depth=3, max_iter=150, learning_rate=.06, min_samples_leaf=25, random_state=0), {'sample_weight': w})}
    out = {}
    for name, (m, params) in models.items():
        oof = np.zeros(len(y))
        for train, test in GroupKFold(5).split(X, y, groups):
            m.fit(X[train], y[train], **{k: v[train] for k, v in params.items()})
            oof[test] = m.predict_proba(X[test])[:, 1]
        lo, hi = band(oof, y)
        m.fit(X, y, **params)
        out[name] = {'model': m, 'lo': lo, 'hi': hi, 'oof_accuracy': float(((oof >= .5) == y).mean())}
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--snapshot', type=Path, required=True)
    p.add_argument('--m4', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--texts', type=Path, help='Write the texts to embed and stop')
    p.add_argument('--vectors', type=Path)
    a = p.parse_args()
    os.umask(0o077)
    with open(a.snapshot, 'rb') as f:
        rows = pickle.load(f)
    by = {r['version']: r for r in rows}
    pairs = [x for x in C.read(a.m4 / 'pairs.json')]
    if a.texts:
        need = sorted({v for x in pairs for v in (x['left'], x['right'])})
        C.write(a.texts, [f"{by[v]['title']} | {by[v]['location']} | " + ' '.join(TAG.sub(' ', by[v]['description']).split())[:1500] for v in need])
        return
    held = set(C.read(a.m4 / 'manifest.json')['holdout']['held_out_employers'])
    barred = {by[v]['key'] for x in pairs if x['split'] != 'development' for v in (x['left'], x['right'])}
    with C.Meter() as prep:
        weak = weak_pairs(rows, held, barred)
        ready = {r['version']: prepare(r) for a_, b_, *_ in weak for r in (a_, b_)}
        ready |= {v: prepare(by[v]) for x in pairs for v in (x['left'], x['right'])}
        X = np.array([features(ready[a_['version']], ready[b_['version']]) for a_, b_, *_ in weak])
    y, groups = np.array([w[2] for w in weak]), np.array([w[3] for w in weak])
    with C.Meter() as training:
        models = fit(X, y, groups)
    Z = np.array([features(ready[x['left']], ready[x['right']]) for x in pairs])
    with C.Meter() as scoring:
        scores = {n: m['model'].predict_proba(Z)[:, 1] for n, m in models.items()}
    if a.vectors:
        need = sorted({v for x in pairs for v in (x['left'], x['right'])})
        V = dict(zip(need, np.load(a.vectors).astype('float32')))
        scores['minilm'] = np.array([V[x['left']] @ V[x['right']] for x in pairs])
    C.write(a.out, {'training': {'pairs': len(y), 'same': int(y.sum()), 'employers': len(set(groups)), 'label_source': 'provider fields only',
                                 'by_employer': dict(Counter(groups.tolist()))},
                    'bands': {n: {k: m[k] for k in ('lo', 'hi', 'oof_accuracy')} for n, m in models.items()}, 'features': FEATURES,
                    'logistic_weights': dict(zip(FEATURES, models['logistic']['model'][-1].coef_[0].round(3).tolist())),
                    'cost': {'prepare': prep.value, 'train': training.value, 'score_200_pairs': scoring.value},
                    'rows': [{'left': x['left'], 'right': x['right'], 'split': x['split'], 'stratum': x['stratum'], 'employer': x['employer'], 'features': Z[i].round(4).tolist(),
                              **{n: float(s[i]) for n, s in scores.items()}} for i, x in enumerate(pairs)]})
    print(json.dumps({k: v for k, v in C.read(a.out).items() if k != 'rows'}, indent=1))


if __name__ == '__main__':
    main()
