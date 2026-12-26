"""Frozen samples of retained public adverts for reading. Offline; needs the disposable restore (see README there).

  project   run the real M5 projection over every current version and cache blocks below --work (private)
  sample    one advert per distinct wording per employer, plus adverts with no hit at all, frozen by digest

The broad pattern only decides what a reader sees. It never supplies a label.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re

NET = re.compile(r"visa|sponsor|rights? to work|work(?:ing)? (?:permit|authori[sz]ation|rights)|(?:authori[sz]|eligib|entitle|permi(?:t|ss))\w* to "
                 r"(?:live and |legally )?work|immigration|citizen|nationalit|\bnationals?\b|clearance|\bvett(?:ed|ing)\b|\bBPSS\b|\bITAR\b|export control|"
                 r"permanent resid|leave to remain|settled status|green card|\bH-?1B\b", re.I)
DEV_BEFORE = '2026-12-01'   # development wording is older as well as from other employers
SENTENCE = re.compile(r'(?<=[.!?])\s+(?=[A-Z"“(])|\n+')


def connect(work):
    import psycopg
    from psycopg.rows import dict_row
    return psycopg.connect(host=str((work / 'sock').resolve()), dbname='jobwatch', user='postgres', row_factory=dict_row, autocommit=True)


ROWS = """SELECT v.id,v.evidence,v.evidence_sha256,v.origin,p.provider,p.board,p.native_id,s.region,d.slug,d.split,d.kept,d.status,
  d.is_current,d.net,v.title,v.observed_at::text AS observed_at,v.posting_key FROM ev.doc d JOIN jobwatch.posting_versions v ON v.id=d.version_id
  JOIN jobwatch.postings p ON p.posting_key=v.posting_key JOIN jobwatch.sources s ON s.id=v.source_id WHERE v.id=ANY(%s)"""


def _project(args):
    work, ids = args
    from jobwatch.analysis.projection import project
    from jobwatch.analysis.retained import source_from_row
    out = []
    with connect(work) as conn:
        for r in conn.execute(ROWS, (ids,)):
            p = project(source_from_row(r))
            keep = ('slug', 'split', 'kept', 'status', 'is_current', 'title', 'observed_at', 'posting_key', 'provider', 'evidence_sha256', 'origin')
            out.append({'version_id': str(r['id']), **{k: r[k] for k in keep}, 'text': p['text'],
                        'blocks': [[b['begin'], b['end'], b['kind'], b['headings']] for b in p['blocks']]})
    return out


def project_all(work, workers):
    with connect(work) as conn:
        # Development may use any version seen before the cutoff; the test side uses only the version current at the snapshot.
        ids = [r['version_id'] for r in conn.execute("""SELECT version_id FROM ev.doc WHERE (split='test' AND is_current)
            OR (split='dev' AND observed_at < %s) ORDER BY version_id""", (DEV_BEFORE,))]
    parts = [(work, ids[i:i + 60]) for i in range(0, len(ids), 60)]
    with ProcessPoolExecutor(workers) as pool, (work / 'projected.jsonl').open('w') as f:
        n = 0
        for part in pool.map(_project, parts):
            for d in part:
                f.write(json.dumps(d) + '\n'); n += 1
    print('projected', n)


def hits(doc):
    """Blocks a reader must see: every block the broad pattern touches."""
    return [i for i, (b, e, *_) in enumerate(doc['blocks']) if NET.search(doc['text'][b:e])]


def signature(doc):
    found = set()
    for i in hits(doc):
        b, e = doc['blocks'][i][:2]
        for s in SENTENCE.split(doc['text'][b:e]):
            if s and NET.search(s):
                found.add(re.sub(r'[^a-z]+', ' ', s.lower()).strip())
    return tuple(sorted(found))


def second_round(work, per_employer):
    """Held-out employers again, but only wording clusters that round one did not include. Drawn after version 2 was committed."""
    docs = [json.loads(x) for x in (work / 'projected.jsonl').open()]
    read = {d['version_id'] for d in json.loads((work / 'sample-test.json').read_text())}
    order = lambda d: sha256((d['version_id'] + 'm6g-sample-2').encode()).hexdigest()
    groups = defaultdict(lambda: defaultdict(list))
    for d in docs:
        if d['split'] == 'test' and (s := signature(d)):
            groups[d['slug']][s].append(d)
    chosen = []
    for slug, clusters in sorted(groups.items()):
        left = sorted((c for c in clusters.values() if not any(x['version_id'] in read for x in c)), key=lambda c: min(map(order, c)))
        for c in left[:per_employer]:
            chosen.append({**min(c, key=order), 'stratum': 'hit', 'cluster_docs': len(c), 'cluster_kept': sum(x['kept'] for x in c),
                           'employer_hit_docs': sum(map(len, clusters.values())), 'employer_clusters': len(clusters)})
    chosen.sort(key=order)
    for n, d in enumerate(chosen, 1):
        d['doc'] = f'R{n:03d}'
    path = work / 'sample-round2.json'
    path.write_text(json.dumps(chosen))
    print('round2 adverts', len(chosen), 'employers', len({d['slug'] for d in chosen}), 'unread clusters available',
          sum(not any(x['version_id'] in read for x in c) for g in groups.values() for c in g.values()), 'adverts covered', sum(d['cluster_docs'] for d in chosen),
          'sha256', sha256(path.read_bytes()).hexdigest()[:16])


def sample(work, per_employer, silent):
    docs = [json.loads(x) for x in (work / 'projected.jsonl').open()]
    order = lambda d: sha256((d['version_id'] + 'm6g-sample-1').encode()).hexdigest()
    for split in ('dev', 'test'):
        groups, quiet = defaultdict(lambda: defaultdict(list)), []
        for d in docs:
            if d['split'] == split:
                s = signature(d)
                (groups[d['slug']][s] if s else quiet).append(d)
        chosen = []
        for slug, clusters in sorted(groups.items()):
            # Adverts the owner's screening keeps come first, then larger clusters; ties by fixed hash.
            ranked = sorted(clusters.values(), key=lambda c: (-sum(x['kept'] for x in c), -len(c), min(map(order, c))))
            for c in ranked[:per_employer]:
                d = min(c, key=lambda x: (not x['kept'], order(x)))
                chosen.append({**d, 'stratum': 'hit', 'cluster_docs': len(c), 'cluster_kept': sum(x['kept'] for x in c),
                               'employer_hit_docs': sum(map(len, clusters.values())), 'employer_clusters': len(clusters)})
        seen = defaultdict(int)
        for d in sorted(quiet, key=lambda x: (not x['kept'], order(x))):
            if sum(x['stratum'] == 'silent' for x in chosen) < silent and seen[d['slug']] < 2:
                seen[d['slug']] += 1
                chosen.append({**d, 'stratum': 'silent', 'cluster_docs': 1, 'cluster_kept': int(d['kept'])})
        chosen.sort(key=order)
        for n, d in enumerate(chosen, 1):
            d['doc'] = f'{split[0].upper()}{n:03d}'
        path = work / f'sample-{split}.json'
        path.write_text(json.dumps(chosen))
        hit = [d for d in chosen if d['stratum'] == 'hit']
        print(split, 'adverts', len(chosen), 'with a hit', len(hit), 'employers', len({d['slug'] for d in chosen}), 'kept by screening', sum(d['kept'] for d in chosen),
              '| clusters covered', len(hit), 'of', sum(len(c) for c in groups.values()), '| adverts covered', sum(d['cluster_docs'] for d in hit),
              'of', sum(len(x) for c in groups.values() for x in c.values()), '| quiet adverts', len(quiet), '| sha256', sha256(path.read_bytes()).hexdigest()[:16])


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('action', choices=('project', 'sample', 'round2'))
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('--workers', type=int, default=6)
    p.add_argument('--per-employer', type=int, default=6)
    p.add_argument('--silent', type=int, default=16)
    a = p.parse_args()
    if a.action == 'project':
        project_all(a.work, a.workers)
    elif a.action == 'sample':
        sample(a.work, a.per_employer, a.silent)
    else:
        second_round(a.work, a.per_employer)
