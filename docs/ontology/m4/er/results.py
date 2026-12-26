"""Aggregate results of the four arms over the replicates. Prints counts only, no advert text. Reads files; never calls a model."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from jobwatch.resolution import evaluation
from arms import ARMS

HELD_OUT = ('employer', 'later', 'employer_and_later')
POLICY = ('location_variant', 'separate_city_intake')   # labels that rest on the location decision


def tally(pairs, verdicts, label):
    c = Counter((label[p], verdicts[p]) for p in pairs)
    right = c['same', 'same'] + c['different', 'different']
    wrong = c['same', 'different'] + c['different', 'same']
    n_same, n_diff = (sum(label[p] == v for p in pairs) for v in ('same', 'different'))
    said = c['same', 'same'] + c['different', 'same']
    return {'n': len(pairs), 'same': n_same, 'different': n_diff, 'same_found': c['same', 'same'], 'false_same': c['different', 'same'],
            'different_found': c['different', 'different'], 'false_different': c['same', 'different'],
            'abstained': len(pairs) - right - wrong, 'correct_share': round(right / len(pairs), 3) if pairs else None,
            'same_precision': round(c['same', 'same'] / said, 3) if said else None,
            'same_recall': round(c['same', 'same'] / n_same, 3) if n_same else None}


def auc(pairs, score, label):
    s, d = ([score[p] for p in pairs if label[p] == v] for v in ('same', 'different'))
    return round(sum((x > y) + .5 * (x == y) for x in s for y in d) / (len(s) * len(d)), 3) if s and d else None


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--labels', type=Path, required=True)
    p.add_argument('--runs', type=Path, nargs='+', required=True)
    a = p.parse_args()
    refs = {evaluation.pair_key(x['left'], x['right'], x['relation']): x for x in json.loads(a.labels.read_text())}
    employer = {evaluation.pair_key(x['left'], x['right'], 'opportunity'): x['employers'] for x in json.loads((a.data / 'pairs.json').read_text())}
    label = {k: x['label'] for k, x in refs.items() if x['label'] in ('same', 'different')}
    runs = [{tuple(r['pair']): r for r in json.loads(f.read_text())['rows']} for f in a.runs]
    split = {k: r['split'] for k, r in runs[0].items()}
    held = [k for k in label if split[k] in HELD_OUT]
    groups = {'held_out': held, 'development': [k for k in label if split[k] == 'development'],
              'held_out_without_location_policy': [k for k in held if refs[k].get('reason') not in POLICY],
              'held_out_location_policy_only': [k for k in held if refs[k].get('reason') in POLICY],
              'held_out_reviewed': [k for k in held if refs[k]['basis'] == 'adjudicated'],
              'held_out_automatic': [k for k in held if refs[k]['basis'] != 'adjudicated']}
    groups |= {'split:' + s: [k for k in held if split[k] == s] for s in HELD_OUT}
    by = defaultdict(list)
    for k in held:
        by[employer[k][0] if len(employer[k]) == 1 else 'two employers'].append(k)
    groups |= {'employer:' + e: ks for e, ks in by.items() if len(ks) >= 8}
    out = {'groups': {g: {arm: [tally(ks, {k: r[k]['verdicts'][arm] for k in ks}, label) for r in (runs if arm in ('jev_all', 'rules_jev') else runs[:1])]
                          for arm in ARMS} for g, ks in groups.items()}}
    jev = [{k: r[k]['receipt'].get('scores') for k in r} for r in runs]
    ok = [k for k in runs[0] if all(j[k] for j in jev)]
    out['receipts'] = [dict(Counter(r['receipt']['status'] for r in run.values())) for run in runs]
    out['stability'] = {'pairs': len(ok), 'same_verdict_in_all': sum(len({r[k]['verdicts']['jev_all'] for r in runs}) == 1 for k in ok),
                        'opposite_verdicts': sum({'same', 'different'} <= {r[k]['verdicts']['jev_all'] for r in runs} for k in ok),
                        'max_same_score_range': max((max(j[k]['same'] for j in jev) - min(j[k]['same'] for j in jev) for k in ok), default=None)}
    ranked = [k for k in held if k in set(ok)]
    out['ranking_auc_held_out'] = {'similarity': auc(ranked, {k: runs[0][k]['similarity'] for k in ranked}, label),
                                   'jev_same_score': [auc(ranked, {k: j[k]['same'] for k in ranked}, label) for j in jev]}
    out['jev_on_unresolved_reference'] = [dict(Counter(r[k]['verdicts']['jev_all'] for k in r if k not in label)) for r in runs]
    usage = [r['receipt'].get('usage') or {} for run in runs for r in run.values()]
    out['usage'] = {f: sum(u.get(f, 0) for u in usage) for f in ('input_tokens', 'output_tokens', 'cost')}
    out['reserved_usd'] = round(sum(r['receipt'].get('estimated_usd', 0) for run in runs for r in run.values()), 4)
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
