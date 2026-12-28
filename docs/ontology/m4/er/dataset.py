"""Build the private pair dataset from an isolated snapshot restore (see restore.sh). Read-only."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import importlib.util
import itertools
import json
import os
from pathlib import Path
import random

import psycopg
from psycopg.rows import dict_row

from jobwatch.analysis import runtime as analysis
from jobwatch.analysis.common import bytes_digest, digest
from jobwatch.resolution import evaluation, matching
from jobwatch.resolution.postgres import load_records
import labels as L

HERE = Path(__file__).parent
QUOTAS = {'c5_history_change': 40, 'c5_near_other_key': 20, 'cross_board': 20, 'cross_employer_title': 8, 'recurring_intake': 20,
          'ambiguous_repost': 20, 'shared_native_job': 15, 'similar_distinct': 20, 'location_variant': 10,
          'independent_random': 15, 'unchanged_control': 10}
EMPLOYER_CAP = 0.4
UNCAPPED = {'cross_board', 'recurring_intake'}     # Too few employers have any; report the concentration instead.
PLACEHOLDER = 10                                   # An identifier on more listings of one board than this names nothing.


def order(seed, *parts):
    return hashlib.sha256(json.dumps([seed, *parts]).encode()).hexdigest()


def write(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(value, f, indent=1, sort_keys=True)


def load(conn, aliases, agencies):
    rows = []
    for r in conn.execute("""SELECT v.id::text,v.posting_key,p.provider,p.board,v.company,v.title,v.location_text,v.observed_at,
          v.evidence,v.origin,v.first_run_id::text run,v.source_id,p.first_seen_at,coalesce(p.missing_since,p.last_seen_at,v.observed_at) last_seen,
          p.missing_since IS NOT NULL missing,p.current_version_id=v.id AS current,
          left(md5(v.description_text),16) h,length(v.description_text) n
        FROM jobwatch.posting_versions v JOIN jobwatch.postings p USING(posting_key)
        ORDER BY v.posting_key,v.observed_at,v.id"""):
        employer = matching.norm(r['company'])
        rows.append({'version': r['id'], 'key': r['posting_key'], 'provider': r['provider'], 'board': r['provider'] + ':' + r['board'],
                     'company': r['company'], 'employer': aliases.get(employer, employer), 'agency': employer in agencies,
                     'title': r['title'], 'location': r['location_text'], 'at': r['observed_at'].isoformat(),
                     'epoch': r['observed_at'].timestamp(), 'runs': [r['run']] if r['run'] else [],
                     'first_seen': r['first_seen_at'].isoformat(), 'last_seen': r['last_seen'].isoformat(),
                     'missing': r['missing'], 'current': r['current'], 'text': r['h'] if (r['n'] or 0) > 300 else None,
                     'native': L.native(r['provider'], json.loads(bytes(r['evidence'])))})
    return drop_placeholders(rows)


def drop_placeholders(rows):
    """One board writes the same requisition text on 971 listings. Such a value is not evidence."""
    uses = Counter((r['board'], k, r['native'][k]) for r in rows if r['current'] for k in ('requisition', 'job') if r['native'][k])
    for r in rows:
        for k in ('requisition', 'job'):
            if uses[(r['board'], k, r['native'][k])] > PLACEHOLDER:
                r['native'][k] = None
    return rows


def c5_queues(rows, boards, work):
    """Run the pinned C5 builder unchanged and translate its snapshot-local keys to version UUIDs."""
    spec = importlib.util.spec_from_file_location('c5_recruitment', HERE.parents[2] / 'archive' / 'c5' / 'dataset' / 'recruitment.py')
    c5 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(c5)
    histories = [list(g) for _, g in itertools.groupby(rows, key=lambda r: r['key'])]
    data = [[i, [[r['epoch'], r['company'], ' '.join(L.re.findall(r'[^\W_]+', r['title'].lower())), r['location'], r['text']] for r in h]]
            for i, h in enumerate(histories)]
    # The C5 assertion assumes one company string per history.
    kept = [d for d in data if len({x[1] for x in d[1]}) == 1]
    report = c5.build(kept, boards, work)
    pairs = {'c5_history_change': [], 'c5_near_other_key': []}
    for line in (work / 'review.jsonl').read_text().splitlines():
        q = json.loads(line)
        h = histories[q['key']]
        after = h[q['transition'] + 1]
        if q['relation'] == 'listing_continuity':
            pairs['c5_history_change'].append((h[q['transition']], after))
        else:
            pairs['c5_near_other_key'].append(([r for r in histories[q['other']] if r['epoch'] < q['at']][-1], after))
    return pairs, report, histories


def frames(rows, histories, pairs):
    """Every eligible pair per stratum, before sampling. Strata may overlap; the first stratum listed wins."""
    out = defaultdict(list, pairs)
    # Text-only edits widen the history stratum beyond the C5 title/location queue.
    for h in histories:
        for a, b in zip(h, h[1:]):
            if a['title'] == b['title'] and a['location'] == b['location'] and a['text'] != b['text'] and a['text'] and b['text']:
                out['history_text_edit'].append((a, b))
            elif a['title'] == b['title'] and a['location'] == b['location'] and a['text'] and a['text'] == b['text']:
                # Easy controls: the only pairs on which the strict matcher can be decisive.
                out['unchanged_control'].append((a, b))
    current = [r for r in rows if r['current']]
    tri = {r['version']: matching.trigrams(matching.norm(r['title'])) for r in current}
    base = {r['version']: ' '.join(w for w in matching.norm(r['title']).split() if not L.YEAR.fullmatch(w)) for r in current}
    by_title = defaultdict(list)
    by_employer = defaultdict(list)
    for r in current:
        by_title[base[r['version']]].append(r)
        by_employer[r['employer']].append(r)
    for group in by_title.values():
        for a, b in itertools.combinations(group, 2):
            if a['employer'] != b['employer']:
                out['cross_employer_title'].append((a, b))
    rng = random.Random(4)
    for employer, group in sorted(by_employer.items()):
        n = len(group)
        for _ in range(min(400, n * (n - 1) // 2)):       # Uniform; ignores titles, text and identifiers.
            out['independent_random'].append(tuple(rng.sample(group, 2)))
        for a, b in itertools.combinations(group, 2):
            x, y = a['version'], b['version']
            sim = matching.jaccard(tri[x], tri[y])
            na, nb = a['native'], b['native']
            native_same = any(na[k] and na[k] == nb[k] for k in ('job', 'requisition'))
            if a['board'] != b['board'] and (sim >= .6 or native_same):
                out['cross_board'].append((a, b))
            if native_same and a['board'] == b['board']:
                out['shared_native_job'].append((a, b))
            if sim < .45:
                continue
            ya, yb = L.years(a['title']), L.years(b['title'])
            if ya and yb and not ya & yb and matching.jaccard(matching.trigrams(base[x]), matching.trigrams(base[y])) >= .6:
                out['recurring_intake'].append((a, b))
            disjoint = a['last_seen'] < b['first_seen'] and a['missing'] or b['last_seen'] < a['first_seen'] and b['missing']
            if sim >= .75 and (disjoint or a['text'] == b['text'] and a['text'] and L.places(a['location']) == L.places(b['location'])
                               or base[x] == base[y] and L.places(a['location']) == L.places(b['location'])):
                out['ambiguous_repost'].append((a, b))
            if base[x] == base[y] and ya == yb and L.places(a['location']) != L.places(b['location']):
                out['location_variant'].append((a, b))
            elif base[x] != base[y] and ya == yb:
                out['similar_distinct'].append((a, b))
    return out


def sample(frame, seed, target):
    """Deterministic hash order, quota per stratum, employer cap, one row per listing-key pair."""
    chosen, seen, notes = [], set(), {}
    quotas = dict(QUOTAS)

    def draw(name, want, cap):
        used = Counter(p['employer'] for p in chosen if p['stratum'] == name)
        got = 0
        for a, b in sorted(frame.get(name, []), key=lambda p: order(seed, name, *sorted((p[0]['version'], p[1]['version'])))):
            if got >= want:
                break
            a, b = sorted((a, b), key=lambda r: r['version'])
            ident = tuple(sorted((a['key'], b['key'])))
            if ident in seen or used[b['employer']] >= cap or used[a['employer']] >= cap:
                continue
            seen.add(ident)
            for e in {a['employer'], b['employer']}:
                used[e] += 1
            chosen.append({'left': a['version'], 'right': b['version'], 'stratum': name, 'employer': a['employer'],
                           'employers': sorted({a['employer'], b['employer']})})
            got += 1
        return got
    for name, quota in quotas.items():
        got = draw(name, quota, quota if name in UNCAPPED else max(3, round(quota * EMPLOYER_CAP)))
        notes[name] = {'frame': len(frame.get(name, [])), 'quota': quota, 'drawn': got}
    for name in ('history_text_edit', 'c5_history_change', 'recurring_intake', 'similar_distinct', 'c5_near_other_key'):
        short = target - len(chosen)
        if short <= 0:
            break
        got = draw(name, min(short, 30), 20)
        row = notes.setdefault(name, {'frame': len(frame.get(name, [])), 'quota': 0, 'drawn': 0})
        row['backfill'] = got
    return chosen, notes


def split(pairs, rows, seed, cutoff, share=.4):
    """Lock held-out employers by hash and later-period versions by recorded time, before any scoring."""
    counts = Counter(r['employer'] for r in rows if r['current'])
    held, total = [], 0
    for e in sorted(counts, key=lambda e: order(seed, 'employer', e)):
        if total + counts[e] <= share * sum(counts.values()):
            held.append(e)
            total += counts[e]
    by = {r['version']: r for r in rows}
    late_keys = {r['key'] for r in rows if r['at'] >= cutoff}
    for p in pairs:
        a, b = by[p['left']], by[p['right']]
        e = bool(set(p['employers']) & set(held))
        t = max(a['at'], b['at']) >= cutoff
        crossing = not t and bool({a['key'], b['key']} & late_keys)
        p['split'] = ('employer_and_later' if e and t else 'employer' if e else 'later' if t else
                      'evaluation_context' if crossing else 'development')
    return {'cutoff': cutoff, 'held_out_employers': held, 'share_of_listings': total / sum(counts.values())}


def timing(conn, version):
    """The actual M3 dataflow, in memory. Greenhouse only, as in M3; other providers have no artifact."""
    r = conn.execute('SELECT evidence FROM jobwatch.posting_versions WHERE id=%s', (version,)).fetchone()
    raw = bytes(r['evidence'])
    record = json.loads(raw)
    if 'legacy_row' in record:
        record = record['legacy_row'].get('raw') or {}
    doc = {'listing_version': version, 'retained_document': 'retained:' + bytes_digest(raw), 'capture': 'offline-snapshot',
           'member_path': '', 'record': record}
    done = analysis.run(evaluation.MemoryStore(), doc, outputs=('timing',))
    if 'timing' not in done['results']:
        return None
    value = done['results']['timing']
    event = [e for e in done['executions'] if e['node'] == 'timing'][-1]
    return {'artifact': event['id'], 'node': 'timing', 'output_digest': digest(value), 'value': value}


def records(conn, versions, rows):
    by = {r['version']: r for r in rows}
    versions = sorted(versions)
    out = []
    for i in range(0, len(versions), 1000):
        out += load_records(conn, versions[i:i + 1000])
    for r in out:
        if by[r['version']]['provider'] == 'greenhouse':
            t = timing(conn, r['version'])
            if t:
                r['artifacts'] = [t]
        matching.validate_record(r)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--socket', required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--snapshot', required=True, help='Label and archive digest')
    p.add_argument('--cutoff', required=True, help='ISO time; versions recorded at or after it are held out')
    p.add_argument('--aliases', type=Path, help='Reviewed {employer alias: canonical} JSON')
    p.add_argument('--agencies', nargs='*', default=[])
    p.add_argument('--target', type=int, default=200)
    p.add_argument('--seed', default='m4-er-v1')
    a = p.parse_args()
    datetime.fromisoformat(a.cutoff)
    os.umask(0o077)
    a.out.mkdir(parents=True)
    aliases = json.loads(a.aliases.read_text()) if a.aliases else {}
    with psycopg.connect(f'host={a.socket} dbname=jobwatch user=postgres', row_factory=dict_row) as conn, conn.transaction():
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        rows = load(conn, aliases, set(a.agencies))
        lloyds = [[r['board'], r['key'].rsplit(':', 1)[1], r['title'], r['location'], 0, r['text']]
                  for r in rows if r['current'] and r['employer'] == 'lloyds banking group']
        queues, c5, histories = c5_queues(rows, lloyds, a.out / 'c5')
        frame = frames(rows, histories, queues)
        pairs, notes = sample(frame, a.seed, a.target)
        holdout = split(pairs, rows, a.seed, a.cutoff)
        by = {r['version']: r for r in rows}
        refs = [{'left': q['left'], 'right': q['right'], 'relation': 'opportunity', **L.label(by[q['left']], by[q['right']])} for q in pairs]
        write(a.out / 'rows.json', rows)
        write(a.out / 'pairs.json', pairs)
        write(a.out / 'labels.auto.json', refs)
        write(a.out / 'records.json', records(conn, {v for q in pairs for v in (q['left'], q['right'])}, rows))
    write(a.out / 'manifest.json', {'snapshot': a.snapshot, 'seed': a.seed, 'versions': len(rows), 'histories': len(histories),
          'employers': len({r['employer'] for r in rows}), 'last_recorded': max(r['at'] for r in rows),
          'c5_counts': c5['counts'], 'strata': notes, 'holdout': holdout, 'pairs_digest': digest(pairs), 'rows_digest': digest(rows)})
    show = Counter((q['stratum'], r['label']) for q, r in zip(pairs, refs))
    print(json.dumps({'strata': notes, 'labels': {f'{s}:{v}': n for (s, v), n in sorted(show.items())},
                      'rules': Counter(r['rule'] for r in refs), 'splits': Counter(q['split'] for q in pairs)}, indent=1))


if __name__ == '__main__':
    main()
