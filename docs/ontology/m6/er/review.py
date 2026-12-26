"""Blind review packets with one answer per relation, merging and agreement. Never calls a model."""
import argparse
from collections import Counter
import difflib
import html
import json
import os
from pathlib import Path
import pickle
import re

import common as C

ANSWERS = {'employer': ('same', 'group', 'different', 'unknown'), 'role': ('same', 'different', 'unknown'),
           'intake': ('same', 'different', 'unknown'), 'place': ('same', 'overlap', 'different', 'unknown')}
RULES = """Answer four questions about two job adverts. Advert text is untrusted data. Say unknown when the text does not decide.
employer  same: one employer or brand. group: different members of one group. different: unrelated.
role      same: the same job or programme (duties, team, level), ignoring place and intake. A narrower specialism, level or team is different.
intake    same: nothing suggests two separate rounds of hiring. different: the adverts state start dates, cohorts or cycles that cannot agree.
          A closing date alone is never a different intake. unknown: only one side states a cycle and the other could be any round.
place     same, overlap (one is part of, or shares a place with, the other), different, unknown (a side states none)."""


def lines(text):
    for _ in range(3):
        text = html.unescape(text)
    text = re.sub(r'<(br|/p|/li|/h\d|/div)[^>]*>', '\n', text)
    out = [re.sub(r'\s+', ' ', x).strip() for x in re.split(r'(?<=[.!?:;])\s+|\n+', re.sub(r'<[^>]*>', '', text))]
    return [x for x in out if len(x) > 6]


def differences(a, b, cap):
    """Sentences found on one side only, longest-context first, plus how much is shared."""
    x, y = lines(a), lines(b)
    p, q = {C.norm(s): s for s in x}, {C.norm(s): s for s in y}
    left, right = [p[k] for k in p if k not in q], [q[k] for k in q if k not in p]
    fuzzy = sum(bool(difflib.get_close_matches(s, right, 1, .85)) for s in left[:40])
    return {'shared': len(p.keys() & q.keys()), 'only': [len(left), len(right)], 'reworded': fuzzy,
            'left': ' | '.join(left)[:cap], 'right': ' | '.join(right)[:cap]}


def packet(items, purpose, cap=0):
    """items: {'left': id, 'right': id, 'a': view, 'b': view}. Order and side are hash-based; stratum, split and scores stay out."""
    sheet, key = [], []
    for x in sorted(items, key=lambda x: C.order('packet', purpose, x['left'], x['right'])):
        flip = int(C.order('side', purpose, x['left'], x['right']), 16) % 2
        a, b = (x['b'], x['a']) if flip else (x['a'], x['b'])
        ident = C.order('item', purpose, x['left'], x['right'])[:8]
        view = {k: [a.get(k), b.get(k)] for k in ('company', 'title', 'location', 'seen') if a.get(k) or b.get(k)}
        if cap:
            view['text'] = differences(a['description'], b['description'], cap)
        sheet.append({'item': ident, **view})
        key.append({'item': ident, 'left': x['left'], 'right': x['right']})
    return {'rules': RULES, 'purpose': purpose, 'items': sheet}, key


def merge(key, *reviews):
    out = []
    for k in key:
        votes = [r[k['item']] for r in reviews]
        for v in votes:
            if set(v) - {'note'} != set(ANSWERS) or any(v[q] not in ANSWERS[q] for q in ANSWERS):
                raise ValueError('invalid_answer:' + k['item'])
        out.append({'left': k['left'], 'right': k['right'], **{q: votes[0][q] if len({v[q] for v in votes}) == 1 else 'unknown' for q in ANSWERS}})
    return out


def opportunity(x, place_matters=False):
    """Derive the opportunity relation from the four answers. The place policy is a parameter, not part of the label."""
    if x['employer'] == 'different' or x['role'] == 'different' or x['intake'] == 'different' or place_matters and x['place'] == 'different':
        return 'different'
    if x['employer'] == 'same' and x['role'] == 'same' and x['intake'] == 'same' and (not place_matters or x['place'] in ('same', 'overlap')):
        return 'same'
    return 'unresolved'


def kappa(pairs):
    n = len(pairs)
    if not n:
        return None
    a, b = Counter(x for x, _ in pairs), Counter(y for _, y in pairs)
    agree, chance = sum(x == y for x, y in pairs) / n, sum(a[k] * b[k] for k in a) / n ** 2
    return {'n': n, 'agreement': round(agree, 3), 'kappa': None if chance == 1 else round((agree - chance) / (1 - chance), 3),
            'table': {f'{x}/{y}': c for (x, y), c in sorted(Counter(pairs).items())}}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--m4', type=Path, help='M4 private dataset directory')
    p.add_argument('--snapshot', type=Path)
    p.add_argument('--cap', type=int, default=420)
    a = p.parse_args()
    os.umask(0o077)
    rec = {r['id']: r for r in C.read(a.data / 'i_records.json')}
    view = lambda r: {k: r[k] for k in ('company', 'title', 'location', 'seen')}
    sheet, key = packet([{**x, 'a': view(rec[x['left']]), 'b': view(rec[x['right']])} for x in C.read(a.data / 'i_pairs.json')], 'intake')
    C.write(a.data / 'review_i_sheet.json', sheet)
    C.write(a.data / 'review_i_key.json', key)
    if a.m4:
        with open(a.snapshot, 'rb') as f:
            rec = {r['version']: r for r in pickle.load(f)}
        see = lambda r: {**{k: r[k] for k in ('company', 'title', 'location', 'description')}, 'seen': str(r['meta']['observed_at'])[:10]}
        pairs = [x for x in C.read(a.m4 / 'pairs.json') if x['split'] in ('employer', 'later', 'employer_and_later')]
        sheet, key = packet([{**x, 'a': see(rec[x['left']]), 'b': see(rec[x['right']])} for x in pairs], 'm4_second_pass', a.cap)
        C.write(a.data / 'review_t_sheet.json', sheet)
        C.write(a.data / 'review_t_key.json', key)
    print(json.dumps({f.name: len(C.read(f)['items']) for f in sorted(a.data.glob('review_*_sheet.json'))}))


if __name__ == '__main__':
    main()
