"""Compare a completed review sheet with the frozen labels. Prints counts and, with --show, advert ids that differ."""
import argparse
import csv
import json
from pathlib import Path

KINDS = ('sponsorship', 'work_authorisation', 'citizenship', 'clearance')

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--work', type=Path, required=True)
p.add_argument('--show', action='store_true')
a = p.parse_args()
frozen = {x['doc']: x['labels'] for s in ('test', 'round2') for x in json.loads((a.work / f'labels-{s}.json').read_text())}
sheet = list(csv.reader((a.work / 'review-sheet.csv').open()))[1:]
read = [r for r in sheet if any(c.strip() for c in r[3:8])]
print('adverts filled in', len(read), 'of', len(sheet), '(write "none" in the notes column for an advert with nothing to label)')
for n, kind in enumerate(KINDS, 3):
    pairs = [(r[0], {v.strip().lower() for v in r[n].split('/') if v.strip()}, {x['value'] for x in frozen[r[0]] if x['kind'] == kind}) for r in read]
    same = sum(x == y for _, x, y in pairs)
    if pairs:
        # Cohen's kappa over whole answers, so two readers agreeing on silence is discounted.
        keys = {str(sorted(v)) for _, x, y in pairs for v in (x, y)}
        chance = sum(sum(str(sorted(x)) == k for _, x, _ in pairs) * sum(str(sorted(y)) == k for _, _, y in pairs) for k in keys) / len(pairs) ** 2
        print(kind, f'same {same}/{len(pairs)}', 'kappa', round((same / len(pairs) - chance) / (1 - chance), 2) if chance < 1 else 'undefined')
        if a.show:
            for d, x, y in pairs:
                if x != y:
                    print('  ', d, 'reader', sorted(x), 'frozen', sorted(y))
