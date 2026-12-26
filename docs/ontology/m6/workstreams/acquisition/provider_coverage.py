"""How many more employers would each unsupported job system reach? Independent employer lists, saved UK postings, counts only. No network.

  provider_coverage.py --register gpg.csv --techlist techlist.json --postings DIR_OF_PARQUET --urls DIR_OF_PARQUET

An employer counts for a system when a current UK posting there carries its website, or its exact legal name if that name is unique in the list.
"Reached" means a system this project already collects. Relevance uses the project's own title and location rules, not a hand-made list:
  early     the title states a graduate, junior, internship, placement or apprentice level and no senior one
  target    early, and the screening family is software, platform, AI, data, security, a technology programme or unspecified engineering
Nothing is known about employers without a posting in the saved data, so every count is a lower limit.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[4] / 'src'), str(HERE.parents[1])]
from eval_independent import domain, register
from jobwatch import filtering

HANDLED = {'ashby', 'lever', 'greenhouse', 'workable', 'workday', 'smartrecruiters'}
LEGAL = re.compile(r'\b(limited|ltd|plc|llp|inc)\b')
TARGET = {*filtering.CORE_FAMILIES, 'security', 'data_science', 'technology_programme', 'engineering_generic'}
STUDENT = re.compile(r'\b(intern(ship)?s?|placements?|apprentice(ship)?s?|graduates?|undergraduates?|trainee|year in industry|summer analyst)\b', re.I)


def strict(name):
    return re.sub('[^a-z0-9]', '', LEGAL.sub(' ', re.sub(r'\((uk|u\.k\.)\)', ' ', name.lower())))


def relevant(title):
    """(any early-career title, early-career title in this project's target disciplines)"""
    early = bool(filtering.EARLY.search(title) or STUDENT.search(title)) and not filtering.SENIOR.search(title)
    family = filtering.role_family(title)
    return early, early and family in TARGET and not (family == 'engineering_generic' and filtering.NON_SOFTWARE_DISCIPLINE.search(title))


def employers(a):
    people, _ = register(a.register)
    yield 'large employers', {d: g['names'] for d, g in people.items()}
    yield 'large employers in technology, telecoms or publishing', {d: g['names'] for d, g in people.items() if g['tech']}
    yield 'young technology firms', {d: [n] for d, n in json.loads(a.techlist.read_text())['population'].items()}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('register', 'techlist', 'postings', 'urls'):
        p.add_argument('--' + name, type=Path, required=True)
    a = p.parse_args()
    rows = []
    for f in sorted(a.postings.glob('*.parquet')):
        if f.stat().st_size:
            t = pq.read_table(f, columns=['company', 'company_website', 'title', 'is_stale']).to_pylist()
            rows += [(f.stem, r['company'], domain(r['company_website']) if r['company_website'] else None, *relevant(r['title'] or '')) for r in t
                     if r['company'] and r['is_stale'] is not True]
    out = {'postings read': len(rows), 'groups': {}}
    for label, people in employers(a):
        names = defaultdict(set)
        for d, ns in people.items():
            for n in ns:
                if len(strict(n)) > 3:
                    names[strict(n)].add(d)
        on, early, target = defaultdict(set), defaultdict(set), defaultdict(set)
        for system, company, web, is_early, is_target in rows:
            d = web if web in people else next(iter(names[strict(company)])) if len(names.get(strict(company), ())) == 1 else None
            if d:
                on[d].add(system)
                if is_early:
                    early[d].add(system)
                if is_target:
                    target[d].add(system)
        reached = {d for d, s in on.items() if s & HANDLED}
        left, order = {d: s for d, s in on.items() if d not in reached}, []
        every = Counter(x for s in on.values() for x in s)
        table = {x: {'employers': n, 'already reached another way': sum(x in on[d] for d in reached), 'new employers': sum(x in s for s in left.values()),
                     'new, only on this system': sum(s == {x} for s in left.values()), 'new, with an early-career title': sum(x in early[d] for d in left),
                     'new, early and in target disciplines': sum(x in target[d] for d in left)} for x, n in every.most_common() if x not in HANDLED}
        rest = dict(left)
        while rest and len(order) < 10:
            x, n = max(Counter(x for s in rest.values() for x in s).items(), key=lambda v: (v[1], v[0]))
            rest = {d: s for d, s in rest.items() if x not in s}
            order.append((x, n))
        out['groups'][label] = {'employers': len(people), 'with any UK posting': len(on), 'reached now': len(reached), 'not reached': len(left),
                                'reached now, with an early title in target disciplines': sum(bool(target[d] & HANDLED) for d in reached),
                                'greedy order of new employers': order, 'systems': {k: v for k, v in table.items() if v['new employers'] > 1}}
    everyone, fits = defaultdict(set), defaultdict(set)
    for system, company, _, _, is_target in rows:
        everyone[system].add(strict(company))
        if is_target:
            fits[system].add(strict(company))
    handled = set().union(*(fits[s] for s in HANDLED))
    out['all companies in the postings, not independent'] = {s: {'companies': len(everyone[s]), 'with an early title in target disciplines': len(fits[s]),
                                                                'of those not on a reached system': len(fits[s] - handled)}
                                                            for s in sorted(everyone, key=lambda s: -len(fits[s] - handled)) if s not in HANDLED and len(fits[s] - handled) > 2}
    hosts = {}
    for f in sorted(a.urls.glob('*.parquet')):
        if f.stat().st_size > 400 and 'url' in (names := pq.read_schema(f).names):
            t = [r for r in pq.read_table(f, columns=['company', 'url']).to_pylist() if r['url']]
            c = defaultdict(set)
            for r in t:
                c[(urlsplit(r['url']).hostname or '').lower()].add(r['company'])
            common = Counter('.'.join(h.split('.')[-2:]) for h in c).most_common(1)
            hosts[f.stem] = {'hosts': len(c), 'on the provider\'s own domain': common[0][1] if common else 0, 'provider domain': common[0][0] if common else None}
    out['posting hosts'] = {k: hosts[k] for k in ('teamtailor', 'successfactors', 'pinpoint', 'icims', 'oracle', 'eightfold', 'dayforce', 'bamboohr', 'phenom', 'avature', 'personio',
                                                  'recruitee') if k in hosts}
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
