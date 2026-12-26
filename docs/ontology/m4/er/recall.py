"""Candidate recall against positives found without the blocker, plus a probe of what the blocker leaves out."""
import argparse
from collections import Counter, defaultdict
import itertools
import json
from multiprocessing import Pool
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from jobwatch.resolution import matching
from jobwatch.resolution.postgres import load_records
from dataset import order, write
import labels as L

_pool = {}


def positives(rows, limit_per_rule, seed):
    """All pairs whose native evidence supports `same`. Titles, text and scores are not used to find them."""
    groups = defaultdict(list)
    current = {r['key']: r for r in rows if r['current']}
    pairs = [(r, current[r['key']]) for r in rows if not r['current'] and r['key'] in current]
    for r in current.values():
        if r['native']['requisition']:
            groups[(r['employer'], r['native']['requisition'])].append(r)
    for g in groups.values():
        pairs += itertools.combinations(g, 2)
    found, counts, taken = [], Counter(), set()
    for a, b in sorted(pairs, key=lambda p: order(seed, 'recall', p[0]['version'], p[1]['version'])):
        lab = L.label(a, b)
        if lab['label'] != 'same':
            continue
        changed = a['key'] != b['key'] or a['title'] != b['title'] or a['location'] != b['location'] or a['text'] != b['text']
        kind = ('cross_board' if a['board'] != b['board'] else 'cross_key' if a['key'] != b['key'] else
                'retitled_history' if a['title'] != b['title'] else 'edited_history' if changed else 'unchanged_history')
        counts[kind] += 1
        unit = (kind, *sorted({a['key'], b['key']}))
        if unit not in taken and sum(x['kind'] == kind for x in found) < limit_per_rule:
            taken.add(unit)
            found.append({'query': a['version'], 'target': b['version'], 'kind': kind, 'rule': lab['rule']})
    return found, dict(counts)


def _init(population):
    _pool['full'] = population
    # Ablation: same text, but no identifier route can fire.
    _pool['text'] = [dict(r, key='', cross_site_key='', url='', route='') for r in population]


def _query(task):
    q, target, mode = task
    if mode == 'text':
        q = dict(q, key='', cross_site_key='', url='', route='')
    pop = [r for r in _pool[mode] if r['version'] != q['version']]
    got = matching.candidates(q, pop, dict(matching.BLOCK_POLICY))
    picked = {r['version']: r['reasons'] for r in got['selected']}
    return q['version'], target, mode, picked, [r['version'] for r in got['budget_excluded']]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--socket', required=True)
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--per-kind', type=int, default=45)
    p.add_argument('--probe-queries', type=int, default=40)
    p.add_argument('--seed', default='m4-er-v1')
    a = p.parse_args()
    rows = json.loads((a.data / 'rows.json').read_text())
    by = {r['version']: r for r in rows}
    refs, totals = positives(rows, a.per_kind, a.seed)
    current = [r['version'] for r in rows if r['current']]
    if len(current) > matching.MAX_POPULATION:
        raise SystemExit('Population above the harness cap: define bounded scopes first')
    probe = sorted(current, key=lambda v: order(a.seed, 'probe', v))[:a.probe_queries]
    need = sorted(set(current) | {x['query'] for x in refs})
    with psycopg.connect(f'host={a.socket} dbname=jobwatch user=postgres', row_factory=dict_row) as conn:
        recs = {}
        for i in range(0, len(need), 1000):
            recs.update((r['version'], matching.compact(r)) for r in load_records(conn, need[i:i + 1000]))
    tasks = [(recs[x['query']], x['target'], m) for x in refs for m in ('full', 'text')] + [(recs[v], None, 'full') for v in probe]
    with Pool(8, _init, ([recs[v] for v in current],)) as pool:
        got = pool.map(_query, tasks, chunksize=4)
    hits = defaultdict(Counter)
    kinds = {(x['query'], x['target']): x['kind'] for x in refs}
    volumes, unretrieved = [], []
    for q, target, mode, picked, excluded in got:
        if target:
            k = kinds[(q, target)]
            hits[mode][k + ':total'] += 1
            hits[mode][k + ':hit'] += target in picked
            hits[mode][k + ':budget_excluded'] += target in excluded
        else:
            volumes.append(len(picked))
            # What was left out: same-employer first, then everything else. Goes to blind adjudication.
            rest = [v for v in current if v != q and v not in picked]
            mates = [v for v in rest if by[v]['employer'] == by[q]['employer']]
            for scope, pool_ in (('employer', mates), ('other', [v for v in rest if by[v]['employer'] != by[q]['employer']])):
                if pool_:
                    v = min(pool_, key=lambda v: order(a.seed, 'miss', q, v))
                    lab = L.label(by[q], by[v])
                    unretrieved.append({'left': min(q, v), 'right': max(q, v), 'scope': scope, 'weight': len(pool_), 'relation': 'opportunity', **lab})
    write(a.data / 'recall_reference.json', refs)
    write(a.data / 'missed_probe.json', unretrieved)
    summary = {'reference_positives_available': totals, 'recall': {m: dict(c) for m, c in hits.items()}, 'population': len(current),
               'candidates_per_query_mean': sum(volumes) / max(1, len(volumes)),
               'probe_unretrieved_pairs': dict(Counter(x['scope'] + ':' + x['label'] for x in unretrieved))}
    write(a.data / 'recall.json', summary)
    print(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()
