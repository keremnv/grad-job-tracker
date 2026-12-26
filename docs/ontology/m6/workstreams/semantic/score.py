"""Score condition readings against frozen labels. Offline; prints counts, and disputed quotes only with --show (private)."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import random

KINDS = ('sponsorship', 'work_authorisation', 'citizenship', 'clearance')
FIELDS = ('assertion', 'kind', 'modality', 'availability', 'condition_text', 'wording')
CONTRACT = {'detail': 'ConditionClaim', 'fields': FIELDS, 'choices': {
    'kind': KINDS, 'modality': ('required', 'preferred', 'accepted', 'explicitly_waived', 'unresolved'),
    'availability': ('offered', 'conditional', 'unavailable')}}


def extract(text, blocks):
    """The production annotator and mapping, through a real CAS round trip."""
    from jobwatch.analysis import condition_cas, condition_mappings
    full = [{'begin': b[0], 'end': b[1], 'kind': b[2], 'headings': b[3], 'ordinal': i, 'field_path': '/x', 'html_path': ''} for i, b in enumerate(blocks)]
    projection = {'text': text, 'blocks': full, 'status': 'projected'}
    return condition_mappings.mapped(projection, condition_cas.annotate(projection), CONTRACT, condition_mappings.MAPPING)


def predictions(doc):
    r = extract(doc['text'], doc['blocks'])
    out = []
    for c in r['candidates']:
        if not c['review_reasons']:
            d = c['detail']
            out.append({'kind': d['kind'], 'value': d.get('availability') or d['modality'], 'spans': [(e['start_offset'], e['end_offset']) for e in c['evidence'][:1]],
                        'wording': d['wording'], 'condition': d.get('condition_text'), 'scope': c['scope_text']})
    return out, r['unresolved'] + [c for c in r['candidates'] if c['review_reasons']]


def prf(tp, fp, fn):
    p, r = tp / (tp + fp) if tp + fp else None, tp / (tp + fn) if tp + fn else None
    return {'tp': tp, 'fp': fp, 'fn': fn, 'precision': p, 'recall': r, 'f1': 2 * p * r / (p + r) if p and r else (0.0 if tp + fp + fn else None)}


def compare(docs, labels, predict):
    """Advert-level (kind, value) sets. A wrong value for a stated kind counts as one false claim and one miss."""
    rows = []
    for d in docs:
        gold = {(x['kind'], x['value']) for x in labels[d['doc']]['labels']}
        got = {(x['kind'], x['value']) for x in predict(d)}
        rows.append({'doc': d['doc'], 'slug': d['slug'], 'tp': gold & got, 'fp': got - gold, 'fn': gold - got})
    return rows


def summary(rows, seed=7, rounds=2000):
    total = lambda rs, k=None: prf(*(sum(sum(1 for x in r[f] if k is None or x[0] == k) for r in rs) for f in ('tp', 'fp', 'fn')))
    out = {'all': total(rows), **{k: total(rows, k) for k in KINDS}}
    # Adverts of one employer share boilerplate, so uncertainty is resampled over employers.
    groups, rng = defaultdict(list), random.Random(seed)
    for r in rows:
        groups[r['slug']].append(r)
    names, draws = sorted(groups), defaultdict(list)
    for _ in range(rounds):
        t = total([r for n in rng.choices(names, k=len(names)) for r in groups[n]])
        for m in ('precision', 'recall', 'f1'):
            if t[m] is not None:
                draws[m].append(t[m])
    out['interval_95_by_employer'] = {m: [round(sorted(v)[int(len(v) * q)], 3) for q in (.025, .975)] for m, v in draws.items()}
    return out


def paired(a, b, seed=7, rounds=4000):
    """Difference in F1 (a minus b) on the same adverts, resampling employers."""
    f1 = lambda rs: (lambda tp, fp, fn: 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 0.0)(*(sum(len(r[k]) for r in rs) for k in ('tp', 'fp', 'fn')))
    groups, rng = defaultdict(list), random.Random(seed)
    for x, y in zip(a, b):
        groups[x['slug']].append((x, y))
    names, draws = sorted(groups), []
    for _ in range(rounds):
        s = [p for n in rng.choices(names, k=len(names)) for p in groups[n]]
        draws.append(f1([x for x, _ in s]) - f1([y for _, y in s]))
    draws.sort()
    return {'difference': round(f1(a) - f1(b), 3), 'interval_95': [round(draws[int(rounds * q)], 3) for q in (.025, .975)],
            'share_of_draws_at_or_below_zero': round(sum(d <= 0 for d in draws) / rounds, 3)}


def weighted(rows, weights):
    """The same counts with each wording cluster counted once per current advert that uses it."""
    return prf(*(sum(weights[r['doc']] * len(r[k]) for r in rows) for k in ('tp', 'fp', 'fn')))


def synthetic(path):
    wrong = []
    for c in json.loads(path.read_text()):
        head = c.get('heading')
        text = (head + '\n' if head else '') + c['text']
        n = len(head) + 1 if head else 0
        blocks = ([[0, n - 1, 'heading', []]] if head else []) + [[n, len(text), 'p', [0] if head else []]]
        got = sorted({(p['kind'], p['value']) for p in predictions({'text': text, 'blocks': blocks})[0]})
        if got != sorted(map(tuple, c['expect'])):
            wrong.append((c['id'], got, c['expect']))
    return wrong


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work', type=Path)
    p.add_argument('--split', choices=('dev', 'test', 'round2'), default='dev')
    p.add_argument('--show', action='store_true')
    a = p.parse_args()
    print('synthetic cases wrong:', synthetic(Path(__file__).with_name('synthetic_cases.json')))
    if a.work:
        docs = json.loads((a.work / f'sample-{a.split}.json').read_text())
        labels = {x['doc']: x for x in json.loads((a.work / f'labels-{a.split}.json').read_text())}
        cache = {d['doc']: predictions(d) for d in docs}
        rows = compare(docs, labels, lambda d: cache[d['doc']][0])
        s = summary(rows)
        for k in ('all', *KINDS):
            print(k, {x: round(y, 3) if isinstance(y, float) else y for x, y in s[k].items()})
        print(s['interval_95_by_employer'], 'unresolved mentions', sum(len(v[1]) for v in cache.values()))
        if a.show:
            for r in rows:
                if r['fp'] or r['fn']:
                    print(r['doc'], r['slug'], 'WRONG', sorted(r['fp']), 'MISSED', sorted(r['fn']))
                    for x in cache[r['doc']][0]:
                        if (x['kind'], x['value']) in r['fp']:
                            print('    claimed', x['kind'], x['value'], '|', x['wording'][:260])
            for doc, (_, un) in cache.items():
                for u in un:
                    print('  mention', doc, u.get('kind') or u['detail']['kind'], u.get('reason') or u['review_reasons'], '|', u['evidence'][0]['exact_quote'][:160].replace('\n', ' '))
