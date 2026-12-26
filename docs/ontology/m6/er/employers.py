"""Track E: can names alone tell one legal entity, one corporate group and unrelated employers apart? Labels are company numbers and filed parents."""
import argparse
from collections import Counter, defaultdict
import csv
import json
import os
from pathlib import Path

import numpy as np

import common as C

KS = (1, 5, 20, 50)
CLASSES = ('same', 'group', 'unrelated')
FEATURES = ('equal', 'core_equal', 'trigram', 'words', 'contained', 'first_word', 'rare_shared', 'extra_words', 'length')


def neighbours(names, k, words=False):
    """Top-k other names by TF-IDF cosine, for every name."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    v = TfidfVectorizer(token_pattern=r'\S+', sublinear_tf=True, dtype=np.float32) if words else TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 3), sublinear_tf=True, max_df=.1, dtype=np.float32)
    M = v.fit_transform(names)
    T, out = M.T.tocsr(), []
    for i in range(0, M.shape[0], 512):
        S = (M[i:i + 512] @ T).tocsr()
        for n, (a, b) in enumerate(zip(S.indptr, S.indptr[1:])):
            ids, s = S.indices[a:b], S.data[a:b]
            ok = ids != i + n
            ids, s = ids[ok], s[ok]
            if ids.size > k:
                top = np.argpartition(-s, k - 1)[:k]
                ids, s = ids[top], s[top]
            o = np.lexsort((ids, -s))
            out.append((ids[o], s[o]))
    return out


def features(a, b, rarity):
    x, y = C.core(a), C.core(b)
    u, v = set(x.split()), set(y.split())
    both = u & v
    return [float(C.norm(a) == C.norm(b)), float(x == y), C.jaccard(C.grams(x), C.grams(y)), C.jaccard(u, v), len(both) / min(len(u), len(v)) if u and v else 0.,
            float(x.split()[:1] == y.split()[:1]), max((rarity[w] for w in both), default=0.), float(len(u ^ v)), float(min(len(u), len(v)))]


def recall(targets, near, at):
    """Mean over queries of (any target within k). targets: {name index: set of name indexes}."""
    out = {}
    for k in KS:
        hit = [bool(t & set(near[at(q)][0][:k].tolist())) for q, t in targets.items()]
        out[str(k)] = round(sum(hit) / len(hit), 4) if hit else None
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    os.umask(0o077)
    entities = C.read(a.data / 'e_entities.json')
    names, owner = [], []
    for i, e in enumerate(entities):
        for n in e['names']:
            names.append(n)
            owner.append(i)
    normal = [C.norm(n) for n in names]
    df = Counter(w for n in names for w in set(C.core(n).split()))
    rarity = {w: float(np.log(len(names) / c)) for w, c in df.items()}
    with C.Meter() as m1:
        grams = neighbours(normal, 50)
    with C.Meter() as m2:
        words = neighbours(normal, 50, True)
    of, group = defaultdict(set), defaultdict(set)
    for i, o in enumerate(owner):
        of[o].add(i)
        group[entities[o]['group']].add(i)
    alias = {i: of[o] - {i} for i, o in enumerate(owner) if len(of[o]) > 1}
    hard = {i: t for i, t in ((i, {j for j in t if C.core(names[j]) != C.core(names[i])}) for i, t in alias.items()) if t}
    kin = {i: group[entities[o]['group']] - of[o] for i, o in enumerate(owner) if entities[o]['group_size'] > 1}
    kin = {i: t for i, t in kin.items() if t}
    out = {'names': len(names), 'cost': {'trigram': m1.value, 'words': m2.value},
           'retrieval': {r: {'renamed_or_restyled': recall(hard, near, lambda q: q), 'any_group_member': recall(kin, near, lambda q: q)} for r, near in (('trigram', grams), ('words', words))},
           'queries': {'renamed_or_restyled': len(hard), 'any_group_member': len(kin)}}
    shared = lambda i, t: max((len(set(C.core(names[i]).split()) & set(C.core(names[j]).split())) for j in t), default=0)
    out['no_word_in_common'] = {'renamed_or_restyled': round(sum(shared(i, t) == 0 for i, t in hard.items()) / len(hard), 4), 'any_group_member': round(sum(shared(i, t) == 0 for i, t in kin.items()) / len(kin), 4)}
    # Pairs a name matcher would actually be asked about: the ten nearest names of every multi-name or grouped entity, plus a hash sample of the rest.
    ask = [i for i, o in enumerate(owner) if len(of[o]) > 1 or entities[o]['group_size'] > 1 or int(C.order('ask', entities[o]['number'])[:4], 16) % 8 == 0]
    seen, X, y, split, unit, strong = set(), [], [], [], [], []
    for i in ask:
        for j in {*grams[i][0][:10].tolist(), *alias.get(i, ())}:
            key = (min(i, j), max(i, j))
            if key in seen:
                continue
            seen.add(key)
            s, t = entities[owner[i]], entities[owner[j]]
            if s['split'] != t['split']:
                continue                                     # a pair across the split would leak a name
            X.append(features(names[i], names[j], rarity))
            y.append(0 if owner[i] == owner[j] else 1 if s['group'] == t['group'] else 2)
            split.append(s['split'])
            unit.append(s['group'])
            strong.append(key)
    X, y, split = np.array(X), np.array(y), np.array(split)
    out['pairs'] = {s: {c: int(((split == s) & (y == n)).sum()) for n, c in enumerate(CLASSES)} for s in ('dev', 'test')}
    test = split == 'test'

    def verdict(mask):
        c = Counter(y[test & mask].tolist())
        n = sum(c.values())
        load = Counter(u for u, k in zip(unit, test & mask) if k)
        equal = [sum(1 / load[u] for u, k, v in zip(unit, test & mask, y) if k and v == w) for w in range(3)]
        return {'groups': len(load), 'share_each_group_equal': {k: round(equal[i] / len(load), 4) for i, k in enumerate(CLASSES)} if load else None,
                'accepted': n, **{k: c[i] for i, k in enumerate(CLASSES)}, 'precision_same_entity': round(c[0] / n, 4) if n else None,
                'precision_same_group_or_entity': round((c[0] + c[1]) / n, 4) if n else None, 'recall_same_entity': round(c[0] / max(1, int((test & (y == 0)).sum())), 4)}
    out['rules'] = {'core_name_equal': verdict(X[:, 1] == 1), **{f'trigram_at_least_{t}': verdict(X[:, 2] >= t) for t in (.5, .7, .85)}, 'one_name_contains_the_other': verdict(X[:, 4] == 1)}
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, class_weight='balanced')).fit(X[~test], y[~test])
    z = model.predict(X[test])
    out['three_way_model'] = {'confusion': {f'{CLASSES[t]} read as {CLASSES[q]}': int(((y[test] == t) & (z == q)).sum()) for t in range(3) for q in range(3)},
                              'recall': {CLASSES[t]: round(float((z[y[test] == t] == t).mean()), 4) for t in range(3)}}
    # Unrelated pairs that share a registered postcode are probably undisclosed relations: a floor on label noise.
    post = defaultdict(set)
    for f in ('gpg2025.csv', 'gpg2026.csv'):
        for r in csv.DictReader(open(a.root / 'raw' / f, encoding='utf-8-sig')):
            if r['CompanyNumber'].strip() and r['PostCode'].strip():
                post[r['CompanyNumber'].strip().upper().zfill(8)].add(r['PostCode'].replace(' ', '').upper())
    noise = {}
    for low, high in ((.7, 1.01), (.5, .7), (.3, .5), (0, .3)):
        both = [(entities[owner[i]]['number'], entities[owner[j]]['number']) for (i, j), v, x in zip(strong, y, X) if v == 2 and low <= x[2] < high]
        known = [(s, t) for s, t in both if post[s] and post[t]]
        noise[f'{low}-{min(high, 1)}'] = {'unrelated_pairs': len(both), 'postcodes_known': len(known), 'same_postcode': sum(bool(post[s] & post[t]) for s, t in known)}
    out['unrelated_label_noise'] = noise
    # Anchoring advert employers to a register by exact core name.
    register = defaultdict(set)
    for i, o in enumerate(owner):
        register[C.core(names[i])].add(o)
    postings = Counter(r['company'] for r in C.read(a.data / 'postings.json'))
    anchor = defaultdict(lambda: [0, 0])
    for name, n in postings.items():
        hit = register.get(C.core(name), set())
        kind = 'none' if not hit else 'one_company' if len(hit) == 1 else 'several_companies_one_group' if len({entities[o]['group'] for o in hit}) == 1 else 'several_unrelated_companies'
        anchor[kind][0] += 1
        anchor[kind][1] += n
    out['register_anchor'] = {k: {'names': v[0], 'name_share': round(v[0] / len(postings), 4), 'posting_share': round(v[1] / sum(postings.values()), 4)} for k, v in sorted(anchor.items())}
    # Name pairs linked by shared requisitions: would any name route have proposed them?
    links = [x for x in C.read(a.data / 'e_links.json') if x['accepted']]
    pool = sorted({C.norm(n) for n in postings})
    at = {n: i for i, n in enumerate(pool)}
    near = neighbours(pool, 50)
    rank = lambda x, y: next((n for n, j in enumerate(near[at[x]][0].tolist(), 1) if j == at[y]), None)
    ranks = [min((r for r in (rank(x['left'], x['right']), rank(x['right'], x['left'])) if r), default=None) for x in links]
    out['requisition_links'] = {'accepted': len(links), 'same_core_name': sum(C.core(x['left']) == C.core(x['right']) for x in links),
                                'found_by_trigram_at': {str(k): sum(bool(r and r <= k) for r in ranks) for k in KS}, 'names_in_pool': len(pool),
                                'trigram_similarity': sorted(round(C.jaccard(C.grams(C.core(x['left'])), C.grams(C.core(x['right']))), 2) for x in links)}
    C.write(a.out, out)
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
