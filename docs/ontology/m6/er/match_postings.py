"""Track P semantic matching over a fixed candidate set. Labels are shared requisition numbers, which no feature sees.

Reports three things apart: what blocking lost, how the matcher ranks and decides given its candidates, and the two together.
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path

import numpy as np

import common as C
import intake

FEATURES = ('company_equal', 'company', 'company_contained', 'title_equal', 'title', 'title_contained', 'place_equal', 'place', 'place_contained',
            'place_missing', 'cycle_conflict', 'number_conflict', 'minilm')
CONTEXT = ('same_title_rivals', 'title_rank_gap', 'place_best')
DEPTH = 20


def prepare(r):
    c, t, p = C.core(r['company']), C.norm(r['title']), C.norm(r['location'])
    return {'c': c, 't': t, 'p': p, 'cg': C.grams(c), 'tg': C.grams(t), 'pg': C.grams(p), 'cw': set(c.split()), 'tw': set(t.split()), 'pw': set(p.split()),
            'n': {w for w in t.split() if w.isdigit()}, 'raw': r['title']}


def contained(a, b):
    return len(a & b) / min(len(a), len(b)) if a and b else 0.


def features(a, b, cosine):
    return [float(a['c'] == b['c']), C.jaccard(a['cg'], b['cg']), contained(a['cw'], b['cw']), float(a['t'] == b['t']), C.jaccard(a['tg'], b['tg']), contained(a['tw'], b['tw']),
            float(bool(a['p']) and a['p'] == b['p']), C.jaccard(a['pg'], b['pg']), contained(a['pw'], b['pw']), float(not (a['p'] and b['p'])),
            float(intake.compare(a['raw'], b['raw']) == 'different'), float(bool(a['n'] or b['n']) and a['n'] != b['n']), cosine]


def context(X):
    """What the other candidates of the same query look like: identical titles make any single pair ambiguous."""
    like = X[:, 1] >= .5
    key = X[:, 4] * like
    rivals = ((X[:, 3] == 1) & like).sum()
    order = np.sort(key)[::-1]
    best = np.where(key == order[0], order[0] - (order[1] if order.size > 1 else 0), key - order[0])
    place = X[:, 7] - (X[like, 7].max() if like.any() else 0)
    return np.column_stack([X, np.full(len(X), min(rivals, 20)), best, place])


class FellegiSunter:
    """Unsupervised record linkage: agreement levels per field, two classes, fitted by EM on unlabelled development candidates."""
    def levels(self, X):
        cut = lambda v, *t: np.digitize(v, t)
        return np.column_stack([np.where(X[:, 0] == 1, 3, cut(X[:, 1], .35, .7)), np.where(X[:, 3] == 1, 3, cut(X[:, 4], .4, .75)),
                                np.where(X[:, 9] == 1, 0, 1 + cut(X[:, 8], .3, .7)), X[:, 11].astype(int)])

    def fit(self, X, rounds=60):
        L, self.sizes = self.levels(X), (4, 4, 4, 2)
        self.p, self.m, self.u = .02, [], []
        for j, k in enumerate(self.sizes):
            base = np.bincount(L[:, j], minlength=k) + 1.
            tilt = base * np.linspace(.2, 3, k) if j < 3 else base * np.array([1.5, .5])
            self.m.append(tilt / tilt.sum())
            self.u.append(base / base.sum())
        for _ in range(rounds):
            g = self.score(X, L)
            self.p = float(np.clip(g.mean(), 1e-4, .5))
            for j, k in enumerate(self.sizes):
                a, b = (np.bincount(L[:, j], weights=w, minlength=k) + .5 for w in (g, 1 - g))
                self.m[j], self.u[j] = a / a.sum(), b / b.sum()
        return self

    def fit_blocked(self, X, chance, rounds=60):
        """Chance agreement from random pairs; each field's match agreement from candidates that already agree on another field.
        One EM over blocked candidates instead learns `same employer`, because employer is what blocking selected on."""
        L, R, self.sizes = self.levels(X), self.levels(chance), (4, 4, 4, 2)
        share = lambda v, k, w=None: (lambda c: c / c.sum())(np.bincount(v, weights=w, minlength=k) + .5)
        self.u, got = [share(R[:, j], k) for j, k in enumerate(self.sizes)], [[] for _ in self.sizes]
        for block, fields in ((1, (0, 2, 3)), (0, (1, 2, 3))):
            B, p = L[L[:, block] == 3], .3
            m = {j: share(np.repeat(np.arange(self.sizes[j]), np.arange(1, self.sizes[j] + 1) ** 2), self.sizes[j]) for j in fields[:2]} | {3: np.array([.95, .05])}
            for _ in range(rounds):
                z = np.log(p / (1 - p)) + sum(np.log(m[j][B[:, j]] / self.u[j][B[:, j]]) for j in fields)
                g = 1 / (1 + np.exp(-np.clip(z, -40, 40)))
                p = float(np.clip(g.mean(), 1e-4, .999))
                m = {j: share(B[:, j], self.sizes[j], g) for j in fields}
            for j in fields:
                got[j].append(m[j])
        self.m, self.p = [np.mean(v, axis=0) for v in got], .03
        return self

    def score(self, X, L=None):
        L = self.levels(X) if L is None else L
        z = np.log(self.p / (1 - self.p)) + sum(np.log(self.m[j][L[:, j]] / self.u[j][L[:, j]]) for j in range(len(self.sizes)))
        return 1 / (1 + np.exp(-np.clip(z, -40, 40)))


def decide(scores, low, margin):
    """Index of the accepted candidate, or None. A tie or a close rival means no decision."""
    if not scores.size:
        return None
    o = np.argsort(-scores, kind='stable')
    if scores[o[0]] < low or scores.size > 1 and scores[o[0]] - scores[o[1]] < margin:
        return None
    return int(o[0])


def outcome(q, scores, low, margin, removed=False):
    """link / wrong_link / missed / correct_none for one query; `removed` deletes the true counterparts first."""
    keep = ~q['y'] if removed else np.ones(len(q['y']), bool)
    i = decide(scores[keep], low, margin)
    real = bool(q['targets']) and not removed
    if i is None:
        return 'missed' if real else 'correct_none'
    return 'link' if q['y'][keep][i] else 'near_link' if q['twin'][keep][i] else 'wrong_link'


def summary(qs, name, policy, removed=False):
    c = Counter(outcome(q, q['s'][name], *policy, removed) for q in qs)
    made = c['link'] + c['near_link'] + c['wrong_link']
    real = sum(bool(q['targets']) for q in qs) if not removed else 0
    return {'queries': len(qs), **{k: c[k] for k in ('link', 'near_link', 'wrong_link', 'missed', 'correct_none')}, 'precision': round(c['link'] / made, 4) if made else None,
            'precision_same_employer_and_title': round((c['link'] + c['near_link']) / made, 4) if made else None, 'recall': round(c['link'] / real, 4) if real else None,
            'decided': round(made / len(qs), 4)}


def leaders(qs, name, removed=False):
    """Per query: best score, its lead over the runner-up, whether the best is right."""
    best, lead, right = np.full(len(qs), -1.), np.zeros(len(qs)), np.zeros(len(qs), bool)
    for n, q in enumerate(qs):
        s, y = q['s'][name], q['y']
        if removed:
            s, y = s[~y], y[~y]
        if s.size:
            i = int(np.argmax(s))
            best[n], right[n] = s[i], y[i]
            lead[n] = s[i] - np.partition(s, -2)[-2] if s.size > 1 else np.inf
    return best, lead, right


def tune(qs, name, target=.98):
    """Development only: most links at the target precision, with target-removed copies as extra negatives. Employers weigh equally."""
    size = Counter(q['recruiter'] for q in qs)
    w = np.array([1 / size[q['recruiter']] for q in qs])
    (s, lead, right), (s0, lead0, _) = leaders(qs, name), leaders(qs, name, True)
    best, policy = 0, (2., 0.)
    for margin in (.0001, .02, .05, .1, .2, .4):
        for low in np.unique(np.quantile(s[s >= 0], np.linspace(0, 1, 200))):
            made, false = (s >= low) & (lead >= margin), (s0 >= low) & (lead0 >= margin)
            links, bad = w[made & right].sum(), w[made & ~right].sum() + .1 * w[false].sum()
            if links > best and links / (links + bad) >= target:
                best, policy = links, (float(low), margin)
    return policy


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--routes', type=Path, required=True)
    p.add_argument('--vectors', type=Path, help='Leave out to measure the matchers without embeddings')
    p.add_argument('--use', nargs='+', required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    os.umask(0o077)
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GroupKFold
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    rows = C.read(a.data / 'postings.json')
    at = {r['id']: i for i, r in enumerate(rows)}
    V = np.load(a.vectors, mmap_mode='r') if a.vectors else None
    found = [C.read(a.routes / f'{r}.json')['found'] for r in a.use]
    ready, qs = {}, []
    get = lambda i: ready.setdefault(i, prepare(rows[at[i]]))
    with C.Meter() as making:
        for q in C.read(a.data / 'p_queries.json'):
            ids = list(dict.fromkeys(i for f in found for i, _ in f[q['query']][:DEPTH]))
            left = get(q['query'])
            cos = np.asarray(V[[at[i] for i in ids]], 'float32') @ np.asarray(V[at[q['query']]], 'float32') if ids and V is not None else np.zeros(len(ids))
            X = np.array([features(left, get(i), float(c)) for i, c in zip(ids, cos)]).reshape(-1, len(FEATURES))
            t = set(q['targets'])
            qs.append({**q, 'ids': ids, 'X': context(X) if len(X) else np.zeros((0, len(FEATURES) + 3)), 'y': np.array([i in t for i in ids], bool),
                       'twin': np.array([get(i)['t'] == left['t'] and C.jaccard(get(i)['cg'], left['cg']) >= .5 for i in ids], bool), 's': {}})
    pairs = sum(len(q['ids']) for q in qs)
    dev, test = ([q for q in qs if q['split'] == s] for s in ('dev', 'test'))
    X, y = np.vstack([q['X'] for q in dev]), np.concatenate([q['y'] for q in dev])
    g = np.concatenate([[q['recruiter']] * len(q['ids']) for q in dev])
    size = Counter(q['recruiter'] for q in dev)
    w = np.array([1 / size[k] for k in g])
    w *= len(w) / w.sum()
    n = len(FEATURES)
    kinds = {'logistic': (lambda: make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)), n, 'logisticregression__sample_weight'),
             'logistic_context': (lambda: make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)), n + 3, 'logisticregression__sample_weight'),
             'boosting_context': (lambda: HistGradientBoostingClassifier(max_depth=4, max_iter=150, learning_rate=.08, min_samples_leaf=40, random_state=0), n + 3, 'sample_weight')}
    cost, bounds = {}, np.cumsum([0] + [len(q['ids']) for q in dev])
    for name, (make, width, key) in kinds.items():
        with C.Meter() as m:
            oof = np.zeros(len(y))
            for train, held in GroupKFold(4).split(X, y, g):
                oof[held] = make().fit(X[train][:, :width], y[train], **{key: w[train]}).predict_proba(X[held][:, :width])[:, 1]
            model = make().fit(X[:, :width], y, **{key: w})
        for q, i, j in zip(dev, bounds, bounds[1:]):
            q['s'][name] = oof[i:j]                                  # development thresholds use out-of-fold scores only
        with C.Meter() as s:
            Z = np.vstack([q['X'] for q in test])
            z, k = model.predict_proba(Z[:, :width])[:, 1], 0
            for q in test:
                q['s'][name] = z[k:k + len(q['ids'])]
                k += len(q['ids'])
        cost[name] = {'train': m.value, 'score_test_s': s.value['wall_s']}
    with C.Meter() as m:
        naive = FellegiSunter().fit(X)
        back = [r['id'] for r in rows if r['ats'] != rows[at[dev[0]['query']]]['ats']]
        rng = np.random.default_rng(0)
        chance = np.array([features(get(dev[i]['query']), prepare(rows[at[back[j]]]), 0.) for i, j in zip(rng.integers(len(dev), size=20000), rng.integers(len(back), size=20000))])
        fs = FellegiSunter().fit_blocked(X, chance)
    cost['fellegi_sunter'] = {'train': m.value}
    for q in qs:
        F = q['X']
        q['s']['fellegi_sunter'] = fs.score(F) if len(F) else np.zeros(0)
        q['s']['fellegi_sunter_naive'] = naive.score(F) if len(F) else np.zeros(0)
        q['s']['exact_rule'] = F[:, 0] * F[:, 3]                                         # same employer name, same title, only one such candidate
        q['s']['exact_rule_place'] = F[:, 0] * F[:, 3] * (.5 + .5 * F[:, 8]) if len(F) else np.zeros(0)
        q['s']['weighted'] = .35 * F[:, 1] + .45 * F[:, 4] + .2 * np.where(F[:, 9] == 1, .5, F[:, 7])
        q['s']['minilm'] = F[:, 12]
    names = ['exact_rule', 'exact_rule_place', 'weighted', 'minilm', 'fellegi_sunter_naive', 'fellegi_sunter', 'logistic', 'logistic_context', 'boosting_context']
    if V is None:
        names.remove('minilm')
    policy = {k: (1., .0001) if k == 'exact_rule' else tune(dev, k) for k in names}
    units = C.group(test, lambda q: q['recruiter'])
    real = [q for q in test if q['targets']]
    for q in test:                                                   # one pass, so the bootstrap only averages stored numbers
        q['got'] = {k: outcome(q, q['s'][k], *policy[k]) for k in names}
        q['top'] = {k: bool(q['s'][k].size and q['y'][int(np.argmax(q['s'][k]))]) for k in names}

    def share(rows):
        return sum(rows) / len(rows) if rows else None
    first = lambda k: lambda qq: share([q['top'][k] for q in qq if q['targets']])
    prec = lambda k: lambda qq: share([q['got'][k] == 'link' for q in qq if q['got'][k] in ('link', 'near_link', 'wrong_link')])
    rec = lambda k: lambda qq: share([q['got'][k] == 'link' for q in qq if q['targets']])
    present = [q for q in real if q['y'].any()]
    out = {'routes': a.use, 'embeddings': V is not None, 'depth': DEPTH, 'candidate_pairs': pairs, 'mean_candidates': round(pairs / len(qs), 1), 'features_cost': making.value, 'cost': cost,
           'development': {'queries': len(dev), 'recruiters': len(size), 'policy': policy},
           'test': {'queries': len(test), 'recruiters': len(units), 'with_counterpart': len(real), 'counterpart_reached_matcher': len(present), 'largest_recruiter': max(map(len, units.values()))},
           'same_title_rivals': {str(k): {'queries': len(v), **{m: summary(v, m, policy[m])['recall'] for m in names}} for k, v in
                                 sorted(C.group(present, lambda q: min(int(q['twin'].sum()), 4)).items())},
           'rivals_and_place': {f"{'two or more' if many else 'at most one'} same-title candidates, {'place on both sides' if known else 'place missing'}":
                                {'queries': len(v), 'counterpart_place_text_equal': round(share([bool(q['X'][q['y'], 6].max()) for q in v]), 3), **{m: round(rec(m)(v), 4) for m in names}}
                                for (many, known), v in sorted(C.group(present, lambda q: (int(q['twin'].sum()) > 1, bool((q['X'][q['y'], 9] == 0).any()))).items())},
           'methods': {k: {**summary(test, k, policy[k]), 'counterpart_removed': summary(real, k, policy[k], True),
                           'first_choice_correct_given_candidates': round(first(k)(present), 4), 'first_choice_correct_end_to_end': C.bootstrap(units, first(k), 500),
                           'precision_ci': C.bootstrap(units, prec(k), 500), 'recall_ci': C.bootstrap(units, rec(k), 500)} for k in names},
           'gap_first_choice': C.bootstrap(units, lambda qq: (lambda x, z: None if x is None else x - z)(first('boosting_context')(qq), first('weighted')(qq)), 500)}
    C.write(a.out, out)


if __name__ == '__main__':
    main()
