"""Score the blinded condition answers locally. Never print adverts, notes or individual IDs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

SEMANTIC = Path(__file__).resolve().parents[2] / 'm6/workstreams/semantic'
sys.path.insert(0, str(SEMANTIC))
from score import compare, predictions, summary

FIELDS = {'Sponsorship': 'sponsorship', 'Work authorisation': 'work_authorisation',
          'Citizenship': 'citizenship', 'Clearance': 'clearance'}
MODES = {'required', 'preferred', 'accepted', 'unresolved'}


def read_samples(folder):
    pins = {name: digest for digest, name in
            (line.split() for line in (SEMANTIC / 'frozen.sha256').read_text().splitlines())}
    samples = {}
    for name in ('sample-test.json', 'sample-round2.json'):
        data = (folder / name).read_bytes()
        if sha256(data).hexdigest() != pins[name]:
            raise ValueError('Sample digest mismatch')
        for doc in json.loads(data):
            if doc['doc'] in samples:
                raise ValueError('Duplicate sample')
            samples[doc['doc']] = doc
    return samples


def evaluate(samples, key, export):
    if export['version'] != 1 or not export['answers'].keys() <= key.keys():
        raise ValueError('Unrecognised review export')
    answers = export['answers']
    cases = {case: ref for case, ref in key.items() if isinstance(ref, dict) and ref.get('doc')}
    if len(cases) != len(samples) or {r['doc'] for r in cases.values()} != samples.keys():
        raise ValueError('Review key does not match the frozen samples')
    docs, labels, predicted = [], {}, {}
    uncertain = without_quotes = disagreements = 0
    for case, ref in cases.items():
        doc = samples[ref['doc']]
        if (doc['version_id'], doc['slug']) != (ref['version'], ref['slug']):
            raise ValueError('Version or employer mismatch')
        if case not in answers:
            continue
        answer = answers[case]
        if answer['reading'] == 'Uncertain':
            uncertain += 1
            continue
        if answer['reading'] not in ('Read in full', 'Mention without answer'):
            raise ValueError('Unexpected reading status')
        readings = []
        for field, kind in FIELDS.items():
            values = answer[field]
            allowed = {'offered', 'conditional', 'unavailable'} if kind == 'sponsorship' else MODES
            if not isinstance(values, list) or not set(values) <= allowed or len(set(values)) != len(values):
                raise ValueError('Unexpected condition value')
            readings.extend({'kind': kind, 'value': value} for value in values)
        quotes = answer['note'].strip().splitlines()
        if readings and (not quotes or any(q.strip() not in doc['text'] for q in quotes)):
            without_quotes += 1
        claims, mentions = predictions(doc)
        if answer['reading'] == 'Mention without answer' and not mentions:
            disagreements += 1
        docs.append(doc)
        labels[doc['doc']] = {'labels': readings}
        predicted[doc['doc']] = claims
    rows = compare(docs, labels, lambda doc: predicted[doc['doc']])
    return {'sample_size': len(samples), 'scored': len(rows), 'uncertain': uncertain,
            'missing': len(samples) - len(rows) - uncertain,
            'employers': len({d['slug'] for d in docs}),
            'missing_or_nonmatching_quotes': without_quotes, 'unrecognised_mentions': disagreements,
            'disagreements': sum(bool(r['fp'] or r['fn']) for r in rows),
            'scores': summary(rows) if rows else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('samples', 'key', 'answers'):
        parser.add_argument('--' + option, type=Path, required=True)
    args = parser.parse_args()
    results = evaluate(read_samples(args.samples), json.loads(args.key.read_text()),
                       json.loads(args.answers.read_text()))
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()
