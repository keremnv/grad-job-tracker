"""Collect the private result files into one public file of counts and rates. Refuses to write any employer name or identifier."""
import argparse
import json
from pathlib import Path
import re

import common as C

PARTS = {'text_pairs': 't_results', 'blocking': 'b_results', 'matching': 'm_results', 'matching_employer_first': 'm_employer_first', 'matching_without_embeddings': 'm_no_embeddings',
         'matching_reviewed_employers_upper_bound': 'm_employer_reviewed', 'employers': 'e_results', 'intakes': 'i_results'}


def leaks(text, data):
    """Employer names, ids or addresses that must not be in a public report."""
    words = ' ' + C.norm(text) + ' '
    names = {C.norm(r['company']) for r in C.read(data / 'postings.json')} | {x['recruiter'] for x in C.read(data / 'p_queries.json')} | {C.norm(n) for e in C.read(data / 'e_entities.json') for n in e['names']}
    return sorted(n for n in names if len(n) > 5 and f' {n} ' in words), re.findall(r'https?://\S+|\b[0-9a-f]{16}\b', text)


def tidy(x):
    """Four significant digits: enough for a report, and long decimals no longer look like identifiers."""
    return {k: tidy(v) for k, v in x.items()} if isinstance(x, dict) else [tidy(v) for v in x] if isinstance(x, list) else float(f'{x:.4g}') if isinstance(x, float) else x


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--private', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    m = C.read(a.private / 'v1' / 'manifest.json')
    links = C.read(a.private / 'v1' / 'review_e_links_opus.json')
    accepted = [str(i) for i, x in enumerate(C.read(a.private / 'v1' / 'e_links.json')) if x['accepted']]
    out = {'status': 'offline evaluation; nothing here is approved for production', 'dataset': m,
           'requisition_link_review': {k: sum(links[i] == k for i in accepted) for k in ('same', 'group')}, **{k: tidy(C.read(a.private / f'{v}.json')) for k, v in PARTS.items()}}
    text = json.dumps(out, indent=1, sort_keys=True, ensure_ascii=False)
    names, ids = leaks(text, a.private / 'v1')
    if ids:
        raise SystemExit(f'identifier_in_report:{len(ids)}')
    print('employer-like words to check by eye:', names)
    a.out.write_text(text + '\n')


if __name__ == '__main__':
    main()
