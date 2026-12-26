"""Build the frozen private dataset from retained local files. No network, no model, no matcher output.

Track P  cross-provider postings   label evidence: requisition number in both providers' URLs (never shown to a matcher)
Track E  employer names            label evidence: company number and reported parent in public registers
Track I  recurring intakes         label evidence: blind review only; this file only draws the pairs
"""
import argparse
from collections import Counter, defaultdict
import csv
import glob
import itertools
import os
from pathlib import Path
import re

import duckdb

import common as C
import intake

# Providers whose public URL carries the employer's own requisition number. Eightfold and others expose only their own number.
REQUISITION = {'workday': r'_([A-Za-z]{0,5}[-_]?\d[\w-]*?)(?:-\d{1,2})?/?$', 'phenom': r'/job/([^/?]+)',
               'successfactors': r'(?:jobId|jobReqId|career_job_req_id)=(\d+)', 'taleo_enterprise': r'job=([\w-]+)'}
FRONT = 'phenom'                # A careers front end; the counterpart is the system of record behind it.
MIN_DIGITS = 5                  # Shorter numbers collide between employers.
MIN_ALIAS = 3                   # Shared requisition-and-title pairs needed before two names are treated as one recruiter.
EARLY = re.compile(r'(?i)\b(graduate|graduates|grad|intern|interns|internship|placement|trainee|apprentice|apprenticeship|new grad|'
                   r'summer analyst|industrial|early careers?|student|co-?op|insight|spring week|off[- ]cycle|campus|undergraduate)\b')


def requisition(ats, url):
    m = re.search(REQUISITION[ats], url, re.I) if ats in REQUISITION else None
    return re.sub(r'[^a-z0-9]', '', m[1].lower()) if m else None


def split_of(unit, share=.5):
    return 'dev' if int(C.order('split', unit)[:8], 16) / 16 ** 8 < share else 'test'


def files(root, name):
    return [f for f in sorted(glob.glob(f'{root}/{name}/*.parquet')) if os.path.getsize(f)]


def postings(root):
    """UK postings of 23 December 2026. The two extracts hold URL and location separately; attach a location only when it is unambiguous."""
    db = duckdb.connect()
    db.execute("SET memory_limit='1500MB'; SET threads=4")
    where = defaultdict(set)
    for a, c, t, loc in db.sql(f"SELECT ats_type,company,title,location FROM read_parquet({files(root, 'uk')})").fetchall():
        where[a, c, t].add(loc or '')
    rows = {}
    for a, c, t, u in db.sql(f"SELECT ats,company,title,url FROM read_parquet({files(root, 'uk2')}) WHERE is_stale IS NOT true").fetchall():
        if not (c and t and u):
            continue
        loc = where.get((a, c, t), set())
        rows[C.order('posting', u)[:16]] = {'ats': a, 'company': c, 'title': t, 'location': next(iter(loc)) if len(loc) == 1 else '',
                                            'requisition': requisition(a, u), 'url': u}
    return [{'id': k, **rows[k]} for k in sorted(rows)]


def recruiters(rows):
    """Union names that share several requisition-and-title pairs across providers. Uses no name similarity."""
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            x = parent[x]
        return x
    by = defaultdict(list)
    for r in rows:
        if r['requisition'] and len(re.sub(r'\D', '', r['requisition'])) >= MIN_DIGITS:
            by[r['requisition']].append(r)
    shared, clash = defaultdict(set), Counter()
    for q, group in by.items():
        for a, b in itertools.combinations(group, 2):
            x, y = sorted((C.norm(a['company']), C.norm(b['company'])))
            if x != y and a['ats'] != b['ats']:
                if C.norm(a['title']) == C.norm(b['title']):
                    shared[x, y].add(q)
                else:
                    clash[x, y] += 1
    links = []
    for (x, y), q in sorted(shared.items()):
        links.append({'left': x, 'right': y, 'shared': len(q), 'clashes': clash[x, y], 'accepted': len(q) >= MIN_ALIAS})
        if len(q) >= MIN_ALIAS:
            parent[find(y)] = find(x)
    return find, links, {'number_only_collisions': sum(clash.values()), 'name_pairs_with_collision': len(clash)}


def track_p(rows):
    """Every front-end posting with a requisition, and its counterparts at other providers of the same recruiter."""
    find, links, noise = recruiters(rows)
    unit = lambda r: find(C.norm(r['company']))
    back, schemes = defaultdict(list), set()
    for r in rows:
        if r['ats'] in REQUISITION and r['ats'] != FRONT and r['requisition']:
            back[unit(r), r['requisition']].append(r['id'])
            schemes.add(unit(r))
    queries = []
    for r in rows:
        if r['ats'] == FRONT and r['requisition'] and unit(r) in schemes:
            queries.append({'query': r['id'], 'targets': sorted(back.get((unit(r), r['requisition']), [])), 'recruiter': unit(r)})
    # Keep recruiters whose two systems demonstrably share one numbering scheme.
    proven = Counter(q['recruiter'] for q in queries if q['targets'])
    queries = [dict(q, split=split_of(q['recruiter'])) for q in queries if proven[q['recruiter']] >= MIN_ALIAS]
    return queries, links, noise


def number(s):
    s = (s or '').strip().upper()
    return s.zfill(8) if s else None


def track_e(root):
    """Names by company number, plus the parent named in each group filing."""
    names, parents, source = defaultdict(set), defaultdict(set), defaultdict(set)
    for f in ('gpg2025.csv', 'gpg2026.csv'):
        for r in csv.DictReader(open(f'{root}/raw/{f}', encoding='utf-8-sig')):
            if n := number(r['CompanyNumber']):
                for k in ('EmployerName', 'CurrentName'):
                    names[n].add(' '.join(r[k].split()))
                    source[n].add('gpg')
    child = []
    for f in ('msr2025.csv', 'msr2026.csv'):
        for r in csv.DictReader(open(f'{root}/raw/{f}', encoding='utf-8-sig')):
            n, name = number(r['CompanyNumber']), ' '.join(r['OrganisationName'].split())
            if n and name and not re.fullmatch(r'[A-Z]{0,2}\d{5,8}', name):
                names[n].add(name)
                source[n].add('msr')
                if r['ParentName'].strip() and C.norm(r['ParentName']) != C.norm(name):
                    child.append((n, C.norm(r['ParentName'])))
    by_name = defaultdict(set)
    for n, v in names.items():
        for x in v:
            by_name[C.norm(x)].add(n)
    # A parent is resolved only when exactly one company number carries that name.
    for n, p in child:
        parents[n].add(next(iter(by_name[p])) if len(by_name[p]) == 1 else 'name:' + p)
    root_of = {}

    def find(x):
        while root_of.setdefault(x, x) != x:
            x = root_of[x]
        return x
    for n, ps in parents.items():
        for p in ps:
            root_of[find(n)] = find(p)
    entities = [{'number': n, 'names': sorted({C.norm(x): x for x in sorted(v)}.values()), 'group': find(n), 'has_parent': bool(parents.get(n))}
                for n, v in sorted(names.items())]
    size = Counter(e['group'] for e in entities)
    return [dict(e, group_size=size[e['group']], split=split_of(e['group'])) for e in entities]


def early_career(root):
    db = duckdb.connect()
    db.execute("SET memory_limit='1500MB'; SET threads=4")
    pattern = EARLY.pattern.replace('(?i)', '').replace("'", "''")
    cond = f"regexp_matches(title,'{pattern}','i')"
    sql = f"""SELECT 'stapply' s,ats_type a,company,title,location,'2026-12-23' d FROM read_parquet({files(root, 'uk')}) WHERE {cond}
      UNION ALL SELECT 'wjewell',source_system,company,title,location,first_seen_date FROM read_csv('{root}/raw/wj.csv.gz',header=true,all_varchar=true) WHERE {cond}
      UNION ALL SELECT 'jobdatalabs',ats,company,title,location,cast(snapshot_date AS varchar) FROM read_json_auto('{root}/raw/jdl/*.jsonl.gz') WHERE {cond}"""
    seen = {}
    for s, a, c, t, loc, d in db.sql(sql).fetchall():
        if c and t:
            seen.setdefault((C.norm(c), t.strip(), loc or ''), {'source': s, 'ats': a, 'company': c, 'title': t.strip(), 'location': loc or '', 'seen': d})
    return [{'id': C.order('early', *k)[:16], **seen[k]} for k in sorted(seen)]


STRATA_I = {'years_differ': 60, 'same_year_other_part': 25, 'one_side_states_no_cycle': 25, 'same_cycle_other_words': 40, 'same_cycle_other_place': 20}


def track_i(rows, per_employer=2):
    """Same employer, similar programme wording. The stratum only spreads the sample; it is not a label and reviewers never see it."""
    pools = defaultdict(list)
    for _, group in sorted(C.group(rows, lambda r: C.norm(r['company'])).items()):
        if not 2 <= len(group) <= 1500:
            continue
        dated = [(r, intake.strip(r['title']), re.findall(r'\b20[2-3]\d\b', r['title'])) for r in group]
        with_year = [x for x in dated if x[2]]
        for a, b in itertools.chain(itertools.combinations(with_year[:220], 2), ((x, y) for x in with_year[:40] for y in dated[:220] if not y[2])):
            (r, p, y), (s, q, z) = a, b
            if C.norm(r['title']) == C.norm(s['title']) and C.norm(r['location']) == C.norm(s['location']):
                continue
            sim = C.jaccard(C.grams(p), C.grams(q))
            if sim < .55:
                continue
            words = {w for w in re.findall(intake.WORD, r['title'].lower())} != {w for w in re.findall(intake.WORD, s['title'].lower())}
            name = ('one_side_states_no_cycle' if not z else 'years_differ' if set(y) != set(z) else 'same_year_other_part' if words else
                    'same_cycle_other_words' if p != q else 'same_cycle_other_place')
            pools[name].append((r, s))
    out, used, taken = [], Counter(), set()
    for name, quota in STRATA_I.items():
        got = 0
        for r, s in sorted(pools[name], key=lambda x: C.order('intake', name, *sorted((x[0]['id'], x[1]['id'])))):
            e, pair = C.norm(r['company']), tuple(sorted((r['id'], s['id'])))
            if got == quota:
                break
            if used[name, e] >= per_employer or pair in taken:
                continue
            taken.add(pair)
            used[name, e] += 1
            got += 1
            out.append({'left': pair[0], 'right': pair[1], 'stratum': name, 'employer': e, 'split': split_of(e)})
    return out, {k: {'frame': len(v), 'employers': len({C.norm(r['company']) for r, _ in v}), 'drawn': sum(x['stratum'] == k for x in out)} for k, v in pools.items()}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--root', required=True, help='Private directory with the retained employer-source files')
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    os.umask(0o077)
    a.out.mkdir(parents=True)
    rows = postings(a.root)
    queries, links, noise = track_p(rows)
    entities = track_e(a.root)
    early = early_career(a.root)
    pairs, strata = track_i(early)
    keep = {x for q in pairs for x in (q['left'], q['right'])}
    parts = {'postings': rows, 'p_queries': queries, 'e_links': links, 'e_entities': entities, 'i_records': [r for r in early if r['id'] in keep], 'i_pairs': pairs}
    for name, value in parts.items():
        C.write(a.out / f'{name}.json', value)
    n = Counter(q['split'] for q in queries)
    C.write(a.out / 'manifest.json', {
        'seed': C.SEED, 'digests': {k: C.digest(v) for k, v in parts.items()},
        'postings': len(rows), 'providers': len({r['ats'] for r in rows}), 'employer_names': len({C.norm(r['company']) for r in rows}),
        'P': {'queries': len(queries), 'with_counterpart': sum(bool(q['targets']) for q in queries), 'pairs': sum(len(q['targets']) for q in queries),
              'recruiters': len({q['recruiter'] for q in queries}), 'by_split': dict(n), 'collisions': noise},
        'E': {'entities': len(entities), 'with_several_names': sum(len(e['names']) > 1 for e in entities), 'groups_of_two_or_more': len({e['group'] for e in entities if e['group_size'] > 1}),
              'cross_provider_name_links': len(links), 'accepted_links': sum(x['accepted'] for x in links)},
        'I': {'early_career_titles': len(early), 'strata': strata, 'pairs': len(pairs), 'employers': len({q['employer'] for q in pairs}), 'by_split': dict(Counter(q['split'] for q in pairs))}})
    print((a.out / 'manifest.json').read_text())


if __name__ == '__main__':
    main()
