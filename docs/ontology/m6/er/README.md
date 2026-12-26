# M6g entity-resolution evaluation

Measures four questions separately, because one "same or different" label hides which one failed. Findings: [RESULTS.md](RESULTS.md).
Decisions and next steps: [workstream record](../workstreams/er-evaluation.md).

| Track | Question | Where the labels come from | Size |
| --- | --- | --- | --- |
| P | Is this advert at another provider the same vacancy? | Shared requisition number, hidden from every method | 3,085 adverts, 56 recruiters |
| E | Same company, same group, or unrelated? | Company numbers and parent names in public filings | 21,626 entities |
| I | Same programme, different intake? | Blind review with typed answers | 170 pairs, 96 employers |
| T | Same opportunity, with full text? | M4 labels plus a second blind pass | 135 held-out pairs |

## Rules

- **Splits are by employer.** Linked names and corporate groups stay on one side. Development data is for training, thresholds and error
  analysis.
- **Frozen first.** The datasets, splits and cycle parser were committed in `6f9c794` before any review or scoring
  ([preregistration.json](preregistration.json)).
- **Candidate search and matching are scored apart,** then together.
- **Typed answers.** Reviewers answer employer, role, intake and place. "Same opportunity" is derived, and whether place matters is a
  setting. Group membership never counts as a match.
- **Unknown is an answer.** A tie or close rival gives no decision.
- **Classical models train on provider evidence only,** never on reviewed labels or Jev scores.
- **No calls.** Jev results come from M4's saved answers. MiniLM runs from a local copy with downloads disabled.

## Test-set use

The cross-provider test recruiters were scored with four candidate sets: without embeddings, final, same-name-first, and the reviewed
employer upper bound. One method was repaired after its first test score. M4's held-out pairs were already used in M4.

## Sources

| Source | Use | Terms |
| --- | --- | --- |
| Stapply job compilation, 23 December 2026 | P, I | Compilation published as CC0; advert wording belongs to its authors |
| Two further retained public job compilations, December 2026 | I | Used privately; licence not re-checked here, so nothing is redistributed |
| UK gender pay gap and modern slavery statement registers, 2025 and 2026 | E | Public UK government data; confirm the licence before redistributing |
| M4 private evidence and saved Jev answers | T | Private; see [M4](../../m4/er/README.md) |

Adverts, employer names, labels and per-pair scores stay in a private directory. `report.py` writes counts and rates, stops on
identifiers and lists any employer-like words for a manual check.

## Files

| File | Purpose |
| --- | --- |
| [sources.py](sources.py) | Builds and freezes tracks P, E and I |
| [review.py](review.py) | Blind packets, merging, agreement, derived opportunity label |
| [intake.py](intake.py) | Reads a recruitment cycle from a title |
| [blocking.py](blocking.py), [evaluate_blocking.py](evaluate_blocking.py) | Candidate routes; recall, cost, same-title rivals |
| [match_postings.py](match_postings.py) | Cross-provider matching with abstention |
| [employers.py](employers.py), [intakes.py](intakes.py) | Tracks E and I |
| [textpairs.py](textpairs.py), [evaluate_text.py](evaluate_text.py) | Track T: classical matchers, M4 audit, label sensitivity |
| [embed.py](embed.py) | Local embeddings on CPU |
| [common.py](common.py), [report.py](report.py) | Shared helpers; public results file |

## Reproduce

Needs Python 3.12, numpy 2.5.5, scipy 1.18.1, scikit-learn 1.10.0 and duckdb 2.0.1. Embeddings used torch 2.8.0 (CPU) and transformers
4.57.3 in a separate environment. `$E` holds the retained sources, `$D4` the M4 private dataset, `$P` a new private directory, and
`$MODEL` the local MiniLM copy. `$P/snapshot.pkl` is a list of the restored M4 records with provider fields.

```bash
export PYTHONPATH=docs/ontology/m6/er:src OMP_NUM_THREADS=4; ER=docs/ontology/m6/er
python $ER/sources.py --root $E --out $P/v1                      # compare the digests with preregistration.json
python $ER/review.py --data $P/v1 --m4 $D4 --snapshot $P/snapshot.pkl
# Record typed answers, then save review.merge(key, answers) as labels_i.json and labels_t.json.

# Embedding input for track P: a JSON list of "company | title | location", in postings.json order.
python $ER/embed.py --model $MODEL --texts $P/p_texts.json --out $P/p_vectors.npy --tokens 48 --threads 8

mkdir -p $P/p $P/p_bound
for r in employer_then_title title_grams record_grams record_words; do python $ER/blocking.py --data $P/v1 --route $r --out $P/p/$r.json; done
python $ER/blocking.py --data $P/v1 --route minilm --vectors $P/p_vectors.npy --out $P/p/minilm.json
python $ER/blocking.py --data $P/v1 --route reviewed_employer_then_title --out $P/p_bound/reviewed_employer_then_title.json
cp $P/p_bound/*.json $P/p/
python $ER/evaluate_blocking.py --data $P/v1 --routes $P/p --out $P/b_results.json
python $ER/match_postings.py --data $P/v1 --routes $P/p --use record_words record_grams minilm --vectors $P/p_vectors.npy --out $P/m_results.json
python $ER/match_postings.py --data $P/v1 --routes $P/p --use employer_then_title record_words record_grams --out $P/m_no_embeddings.json
python $ER/match_postings.py --data $P/v1 --routes $P/p --use employer_then_title --out $P/m_employer_first.json
python $ER/match_postings.py --data $P/v1 --routes $P/p_bound --use reviewed_employer_then_title --out $P/m_employer_reviewed.json

python $ER/employers.py --data $P/v1 --root $E --out $P/e_results.json
python $ER/intakes.py --data $P/v1 --out $P/i_results.json
python $ER/textpairs.py --snapshot $P/snapshot.pkl --m4 $D4 --out unused --texts $P/t_texts.json
python $ER/embed.py --model $MODEL --texts $P/t_texts.json --out $P/t_vectors.npy --tokens 256
python $ER/textpairs.py --snapshot $P/snapshot.pkl --m4 $D4 --vectors $P/t_vectors.npy --out $P/t_scores.json
python $ER/evaluate_text.py --data $P/v1 --m4 $D4 --scores $P/t_scores.json --out $P/t_results.json
python $ER/report.py --private $P --out $ER/results.json         # also needs review_e_links_opus.json: {"link index": "same" or "group"}

PYTHONPATH=src python -m unittest tests.test_m6g_er
```

Measured on an 18-thread laptop CPU: every step takes under about 75 seconds, except the track P embeddings (597 seconds on 8 threads). Peak
memory was about 0.9 GB.
