"""Replay the optional word route offline. No requisition, URL or label reaches the index."""
from collections import Counter
from pathlib import Path
import sys
import time

import common
from jobwatch.resolution.word_index import WordIndex


def main(root):
    rows = common.read(root / 'postings.json')
    queries = common.read(root / 'p_queries.json')
    by_id = {r['id']: r for r in rows}
    provider = by_id[queries[0]['query']]['ats']
    def view(row):
        return dict(version=row['id'], company=row['company'], title=row['title'], location=row['location'])

    population = [view(r) for r in rows if r['ats'] != provider]
    start = time.perf_counter()
    index = WordIndex(population)
    built = time.perf_counter()
    totals = Counter()
    for q, scores in zip(queries, index.search([view(by_id[q['query']]) for q in queries], depth=21), strict=True):
        ranked = sorted(scores, key=lambda v: (-scores[v], v))
        # Fixed, untuned stress cases. Delete all true candidates after ranking, without refitting.
        for scenario in ('observed','removed'):
            ids = [v for v in ranked[:20] if scenario == 'observed' or v not in q['targets']]
            for threshold, margin in ((.80,.05),(.95,.10)):
                key = (q['split'], scenario, threshold, margin)
                decision = bool(ids and scores[ids[0]] >= threshold and
                                (len(ids) == 1 or scores[ids[0]] - scores[ids[1]] >= margin))
                answer = 'abstain' if not decision else 'right' if ids[0] in q['targets'] else 'wrong'
                totals[key, answer] += 1
        if not q['targets']:
            continue
        totals[q['split'], 'queries'] += 1
        for k in (5, 20):
            totals[q['split'], k] += bool(set(ranked[:k]) & set(q['targets']))
            totals[q['split'], f'tied at {k}'] += len(ranked) > k and scores[ranked[k-1]] == scores[ranked[k]]
    print(dict(totals), 'population', len(population), 'build seconds', round(built-start, 2),
          'ms per query including ranking', round(1000*(time.perf_counter()-built)/len(queries), 2))


if __name__ == '__main__':
    main(Path(sys.argv[1]))
