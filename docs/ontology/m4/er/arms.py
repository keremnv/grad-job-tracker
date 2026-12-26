"""Four arms over identical frozen pairs and evidence. Offline unless --live and an approved budget are given.

A rules      existing strict deterministic matcher
B similarity transparent weighted similarity, tuned on development labels only
C jev_all    Jev on every pair, same questions and thresholds as M4, no rule veto
D rules_jev  A, with Jev only where A is unresolved (the existing M4 hybrid, including its veto)

Within one replicate C and D share one receipt per identical question, so D adds no calls to C.
"""
import argparse
from collections import Counter, defaultdict
import itertools
import json
import os
from pathlib import Path

from jobwatch.analysis.common import AnalysisError, digest, pack
from jobwatch.resolution import evaluation, matching, runtime
from jobwatch.resolution.jev import JevClient
import labels as L

ARMS = ('rules', 'similarity', 'jev_all', 'rules_jev')
B_DEFAULT = {'revision': 'similarity-v1', 'weights': {'title': .4, 'description': .4, 'location': .2},
             'accept': .9, 'reject': .45, 'source': 'preregistered_default'}
MIN_CLASS = 15
MODEL = 'typesafe/jev-1.16-20261216'


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as f:
        json.dump(value, f, indent=1, sort_keys=True)


def freeze(records, pairs):
    scope = {r['version']: digest(matching.validate_record(r)) for r in records}
    keys = sorted(evaluation.pair_key(p['left'], p['right'], 'opportunity') for p in pairs)
    if len(set(keys)) != len(keys) or not {v for k in keys for v in k[:2]} <= scope.keys():
        raise AnalysisError('invalid_pair_freeze')
    splits = {'|'.join(evaluation.pair_key(p['left'], p['right'], 'opportunity')): p['split'] for p in pairs}
    body = {'records': scope, 'pairs': [list(k) for k in keys], 'splits': splits}
    return {**body, 'digest': digest(body)}


def check(frozen, records):
    if digest({k: v for k, v in frozen.items() if k != 'digest'}) != frozen['digest']:
        raise AnalysisError('modified_pair_freeze')
    scope = {r['version']: matching.validate_record(r) for r in records}
    if {v: digest(r) for v, r in scope.items()} != frozen['records']:
        raise AnalysisError('changed_frozen_evidence')
    return scope, [tuple(p) for p in frozen['pairs']]


def features(a, b):
    """The same allowlisted fields Jev sees; no identifiers, URLs or retrieval scores."""
    ta, tb = matching.norm(a['title']), matching.norm(b['title'])
    wa, wb = (set(zip(*(iter_words[i:] for i in range(3)))) for iter_words in
              (matching.norm(a['description']).split(), matching.norm(b['description']).split()))
    return {'title': matching.jaccard(matching.trigrams(ta), matching.trigrams(tb)),
            'description': 2 * len(wa & wb) / (len(wa) + len(wb)) if wa and wb else None,
            'location': matching.jaccard(L.places(a['location']), L.places(b['location'])) if a['location'] and b['location'] else None,
            'company': matching.norm(a['company']) == matching.norm(b['company']),
            'year_conflict': bool(L.years(a['title']) and L.years(b['title']) and not L.years(a['title']) & L.years(b['title']))}


def score(f, weights):
    used = {k: w for k, w in weights.items() if f[k] is not None and w}
    return sum(w * f[k] for k, w in used.items()) / sum(used.values()) if used else 0.0


def decide(f, config):
    s = score(f, config['weights'])
    if not f['company'] or f['year_conflict']:
        return 'different', s
    return ('same' if s >= config['accept'] else 'different' if s <= config['reject'] else 'unresolved'), s


def tune(frozen, records, labels):
    """Grid search. Refuses any label outside the development split. Utility: +1 correct, -4 false same, -2 false different."""
    scope, _ = check(frozen, records)
    rows = []
    for x in labels:
        k = evaluation.pair_key(x['left'], x['right'], x['relation'])
        if frozen['splits'].get('|'.join(k)) != 'development':
            raise AnalysisError('tuning_label_outside_development')
        if x['label'] in ('same', 'different'):
            rows.append((features(scope[k[0]], scope[k[1]]), x['label']))
    n = Counter(y for _, y in rows)
    if min(n['same'], n['different']) < MIN_CLASS:
        return {**B_DEFAULT, 'development_labels': dict(n), 'source': 'preregistered_default_insufficient_development_labels'}
    grid = [dict(zip(('title', 'description', 'location'), (i / 10, j / 10, (10 - i - j) / 10)))
            for i in range(1, 9) for j in range(1, 10 - i)]
    best = None
    for w in grid:
        for accept, reject in itertools.product((.7, .75, .8, .85, .9, .95), (.2, .3, .4, .5, .6)):
            c = {'weights': w, 'accept': accept, 'reject': reject}
            u = 0
            for f, y in rows:
                v = decide(f, c)[0]
                u += 1 if v == y else 0 if v == 'unresolved' else -4 if v == 'same' else -2
            # Ties: prefer more abstention, then weights nearest the default.
            rank = (u, accept - reject, -sum(abs(w[k] - B_DEFAULT['weights'][k]) for k in w))
            if best is None or rank > best[0]:
                best = (rank, c)
    return {'revision': 'similarity-v1', **best[1], 'source': 'development_grid', 'development_labels': dict(n), 'development_utility': best[0][0]}


def questions(scope, pairs, replicate, model=MODEL):
    store = evaluation.MemoryStore()
    config = {'model': model, 'replicate': str(replicate)}
    return {p: runtime.pair(store, scope[p[0]], scope[p[1]], p[2], target='jev_question', model_config=config)[0] for p in pairs}, config


def run(frozen, records, b_config, *, replicate='1', model=MODEL, provider=None):
    scope, pairs = check(frozen, records)
    asked, config = questions(scope, pairs, replicate, model)
    store, receipts, rows = evaluation.MemoryStore(), {}, []
    for p in pairs:
        left, right = scope[p[0]], scope[p[1]]
        q = asked[p]
        ident = digest(q)
        if ident not in receipts:
            receipts[ident] = provider(q) if provider else {'status': 'not_run', 'request_digest': ident}
        receipt = receipts[ident]
        a, _ = runtime.pair(store, left, right, p[2])
        f = features(left, right)
        b, s = decide(f, b_config)
        blank = {'relation': p[2], 'verdict': 'unresolved', 'reasons': ['no_rules_applied'], 'signals': {}, 'start_years': {}, 'veto_same': False}
        c = matching.hybrid(blank, q, receipt, matching.MODEL_POLICY)
        d, _ = runtime.pair(store, left, right, p[2], target='hybrid_assessment', model_config=config,
                            response_receipt=receipt if a['verdict'] == 'unresolved' else {'status': 'not_needed'})
        rows.append({'pair': list(p), 'split': frozen['splits']['|'.join(p)], 'features': f, 'similarity': s, 'receipt': receipt,
                     'verdicts': dict(zip(ARMS, (a['verdict'], b, c['verdict'], d['verdict'])))})
    return {'freeze_digest': frozen['digest'], 'replicate': replicate, 'model': model, 'similarity_config': b_config,
            'model_statuses': dict(Counter(r['status'] for r in receipts.values())), 'rows': rows}


def report(result, labels):
    """Metrics per split and per evidence basis. Labels enter only here."""
    ref = {evaluation.pair_key(x['left'], x['right'], x['relation']): x for x in labels}
    rows = {tuple(r['pair']): r for r in result['rows']}
    ran = result['model_statuses'].keys() <= {'ok'}
    groups = defaultdict(list)
    for p, r in rows.items():
        groups['all'].append(p)
        groups['split:' + r['split']].append(p)
        groups['held_out' if r['split'] != 'development' else 'tuning'].append(p)
        if p in ref and ref[p].get('basis'):
            groups['basis:' + ref[p]['basis']].append(p)
    out = {}
    for name, members in sorted(groups.items()):
        out[name] = {}
        for arm in ARMS:
            if arm in ('jev_all', 'rules_jev') and not ran:
                out[name][arm] = 'not_run'
                continue
            m = evaluation.metrics(members, {p: rows[p]['verdicts'][arm] for p in members}, {p: ref[p]['label'] for p in members if p in ref})
            out[name][arm] = m
    return {'freeze_digest': result['freeze_digest'], 'labels_digest': digest(labels), 'groups': out}


def estimate(frozen, records, price, replicates=3, model=MODEL):
    """bytes/4 is the expected token count, bytes/3 a cautious one; the client reserves bytes+1024 before dispatch."""
    scope, pairs = check(frozen, records)
    asked, _ = questions(scope, pairs, 1, model)
    store = evaluation.MemoryStore()
    ambiguous = [p for p in pairs if runtime.pair(store, scope[p[0]], scope[p[1]], p[2])[0]['verdict'] == 'unresolved']

    def cost(subset):
        size = [len(pack({k: asked[p][k] for k in ('model', 'state', 'questions')})) for p in subset]
        usd = lambda tokens: round(tokens * price / 1e6 * replicates, 5)
        return {'calls': len(size) * replicates, 'request_bytes_mean': round(sum(size) / max(1, len(size))), 'request_bytes_max': max(size, default=0),
                'expected_tokens': round(sum(size) / 4) * replicates, 'expected_usd': usd(sum(size) / 4),
                'cautious_usd': usd(sum(size) / 3), 'client_reservation_usd': usd(sum(n + 1024 for n in size))}
    return {'model': model, 'usd_per_million_input_tokens': price, 'replicates': replicates,
            'C_all_pairs': cost(pairs), 'D_if_run_alone': cost(ambiguous), 'C_and_D_sharing_receipts': cost(pairs)}


def main():
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest='cmd', required=True)
    for name in ('freeze', 'tune', 'run', 'report', 'estimate'):
        c = s.add_parser(name)
        c.add_argument('--data', type=Path, required=True, help='Private dataset directory')
        c.add_argument('--labels', type=Path)
        c.add_argument('--out', type=Path)
        c.add_argument('--b-config', type=Path)
        c.add_argument('--result', type=Path)
        c.add_argument('--replicate', default='1')
        c.add_argument('--model', default=MODEL)
        c.add_argument('--price', type=float, default=.021)
        c.add_argument('--replay', type=Path)
        c.add_argument('--live', action='store_true')
        c.add_argument('--approved-public-inputs', action='store_true')
        c.add_argument('--ledger', type=Path)
        c.add_argument('--max-calls', type=int)
        c.add_argument('--usd-limit', type=float)
        c.add_argument('--base-url', default='https://openrouter.ai/api')
    a = p.parse_args()
    records = read(a.data / 'records.json')
    if a.cmd == 'freeze':
        value = freeze(records, read(a.data / 'pairs.json'))
        write(a.data / 'frozen.json', value)
        return
    frozen = read(a.data / 'frozen.json')
    if a.cmd == 'tune':
        dev = [x for x in read(a.labels) if frozen['splits']['|'.join(evaluation.pair_key(x['left'], x['right'], x['relation']))] == 'development']
        value = tune(frozen, records, dev)
    elif a.cmd == 'estimate':
        value = estimate(frozen, records, a.price, model=a.model)
    elif a.cmd == 'report':
        value = report(read(a.result), read(a.labels))
    else:
        client = provider = None
        if a.live and a.replay:
            p.error('Live and replay are mutually exclusive')
        if a.replay:
            done = {}
            for line in a.replay.read_text().splitlines():
                x = json.loads(line)
                if x['status'] in ('ok', 'failed'):
                    done[x['request_digest']] = x
            provider = lambda q: done.get(digest(q), {'status': 'not_run', 'request_digest': digest(q)})
        if a.live:
            if not a.approved_public_inputs or None in (a.ledger, a.max_calls, a.usd_limit):
                p.error('Live inference needs approved public inputs, a new ledger, a call cap and a USD cap')
            client = JevClient(api_key=os.environ['TYPESAFE_API_KEY'], base_url=a.base_url, model=a.model, max_calls=a.max_calls,
                               usd_limit=a.usd_limit, usd_per_million=a.price, ledger_path=a.ledger)
            provider = client.evaluate
        try:
            value = run(frozen, records, read(a.b_config) if a.b_config else B_DEFAULT, replicate=a.replicate, model=a.model, provider=provider)
        finally:
            if client:
                client.close()
    write(a.out, value) if a.out else print(json.dumps(value, indent=1))


if __name__ == '__main__':
    main()
