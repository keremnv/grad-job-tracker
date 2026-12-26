# C5 · Candidate generation and identity decisions

20 December 2026 · Proposed experiment · [Architecture](../ARCHITECTURE_V0_1.md)

Jev is the preferred first semantic matcher to evaluate. The mapping and publication code owns the identity definitions. Retain the original listing and application routes independently of every model verdict.

## Retrieval

1. Attach observations to a source-scoped posting using provider-specific continuity rules. Check for incompatible reuse of native keys. Keep uncertain continuity visible.
2. For each changed listing version, union candidate pairs from shared specific application destinations or scoped requisition references, employer aliases plus normalised titles, and substantial shared description text. Ignore tracking parameters only under provider-specific rules. Generic careers URLs are weak evidence.
3. Add ranked lexical retrieval over distinctive title and responsibility terms for paraphrases. Allow a route independent of employer names to catch missing or conflicting aliases. Evaluate an optional vector route by the extra confirmed matches it retrieves. Avoid mandatory location equality and global time cutoffs.
4. Deduplicate unordered version pairs, recording all retrieval reasons. Route exact scoped evidence directly where justified. Unknown pairs stay unknown. Retain candidates excluded by a budget for coverage audits. Use separate time windows for recurring programmes and particular intakes.

## Matching and publication

Ask separate questions about a common programme, the same recruitment opportunity in the same intake, and whether both adverts direct applicants to the same specific application. Only ask applicable questions. A shared portal or common text alone is insufficient. One posting may advertise several opportunities. Keep route equivalence as a candidate observation during the experiment.

Supply attributed evidence from each side, dates with their meanings, application references, location, intake and distinctive passages. Use an explicit insufficient-evidence choice. Apply independent abstention for conflicts and uncertain scores. A model score is evidence about a proposed link. Reopening requires lifecycle evidence separately.

Record the relation, both versions, retrieval reasons, source locators, model and question revision, scores and policy outcome. Reuse identical comparisons. Reconsider affected pairs on changed evidence, changed mappings or corrections. Keep pair decisions outside published C1 identities until reconciled. A link from A to B and another from B to C must not force a merge in the presence of contradictory evidence.

## First experiment

Construct a labelled set independently of the candidate generator. Include known cross-source links, multiple cities sharing text, separate annual intakes, provider migrations, generic links, title changes and ambiguous reposts. Reserve employers and later dates for evaluation. Measure candidate recall per relation, comparison volume and marginal contribution by route. Compare rules alone and rules plus Jev on identical candidates, tracking false merges, precision, recall, abstention, calibration, cost and latency. Also measure missed opportunities end to end. Add Splink if structured comparisons warrant a probabilistic baseline.

Start with shadow scoring. Keep every listing visible. Do not send owner records or private annotations to a model. The initial read-only SQL sizing pass measures pair counts only. No model results or production publication are claimed.

## Candidate generation replay · 20 December 2026

Exploratory same-key continuity proxy. Use [replay.sql](replay.sql) and run `python replay.py histories.json terms.json` on local exports. The SQL is a reference scorer, expensive for large blocks. Run in batches on a snapshot. No posting records are included. The two queries were run in pages against live read-only data for this experiment.

Of 4,309 posting keys and 10,969 versions, 153 keys across 23 companies had a normalised title change. Use the first change per key. Compare against the most recent strictly earlier version per key within the same company name, including historical records. This yielded 52,932 comparisons. Score without using the posting key. A hit retrieves the previous key. The key is a continuity proxy and may itself have been reused.

| Method | Hits | Pairs forwarded |
| --- | ---: | ---: |
| Exact substantial description fingerprint, uncapped | 87 | 109 |
| Title trigram Jaccard, top 5 | 121 | 764 |
| Title trigrams + 0.25 times location trigrams + 2 for same fingerprint, top 5 | 144 | 765 |
| Sørensen–Dice overlap of PostgreSQL search_tsv term sets, top 5 | 147 | 765 |
| Union, top 1 per route with ties | 145 | 186 |
| Union, top 3 per route with ties | 151 | 693 |
| Union, top 5 per route with ties | 151 | 1,190 |
| Union, top 10 per route with ties | 151 | 2,419 |

Here the union combines the weighted trigram and indexed-term routes. Deduplicate per query. Exclude zero scores. The script also prints title BM25 and reciprocal rank fusion baselines. For single-route ties it reports worst, expected under random tie-breaking, best and pair volume. All top-five values above agree across tie treatments. The fingerprint uses 16 hex characters from MD5 over descriptions longer than 300 characters, for comparison only.

Prefer top 3 plus top 3 as a provisional replay baseline. Keep identifiers and independent cross-company retrieval in the wider design. Evaluate cross-source links separately. Titles changed by construction, locations remained identical in 142 cases, and 42 queries came from one employer. Both misses need a review for possible role replacement. No model inference, cross-source recall, held-out validation or production throughput is claimed. Test indexed retrieval against this exhaustive baseline before relying on it.

[Local contrastive blocking pilot](learn/README.md) · Five employer folds, three seeds and two learned variants compared with frozen MiniLM and classical retrieval.

[Expanded dataset audit and GPU handoff](dataset/README.md) · Private recruitment review workflow and reproducible public WDC-B Small retrieval control.
