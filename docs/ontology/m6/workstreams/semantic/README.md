# Reproduce the condition study

Supports the [workstream report](../semantic-retrieval.md). Advert text, employer names, labels and per-advert results stay in a private folder outside Git, called `$WORK` below. This folder holds code, synthetic cases, digests and totals only.

| File | Purpose |
| --- | --- |
| `CODEBOOK.md` | How a reader labels an advert |
| `synthetic_cases.json` | Invented sentences with expected claims; also run as unit tests |
| `corpus.py` | Projects retained adverts and draws the frozen samples |
| `frozen.sha256` | Digests of every sample and label file |
| `score.py`, `baselines.py` | Extraction scores and comparison methods |
| `retrieval.py` | Competency questions, evidence and query times |
| `agreement.py` | Compares a person's review sheet with the frozen labels |
| `validate_ontology.py` | Checks Ossie v0.6 and generates its table |
| `results/` | Totals from each run |

## Order of events

| Commit | What was fixed |
| --- | --- |
| `9725446` | Version 1 rules, codebook and both first samples, before any held-out advert was read |
| `ba1a15a` | Round 1 labels |
| `b17b773` | Comparison methods |
| `87ad02d` | Round 1 results |
| `6c01158` | Version 2 rules, before the round 2 sample was drawn |
| `ddb4cfe` | Round 2 labels and corrected comparison methods |

The first attempt at round 1 stopped before producing any prediction, because two processes shared a temporary file. The file handling was fixed and the run repeated once.

## Commands

Use Python 3.12 with `.[analysis,acquisition,chat-mcp]`, NumPy and scikit-learn. `$WORK` needs a restored backup with migrations 0016 to 0023, the SQL proposal, and the projected adverts. `$MODEL` is a local copy of all-MiniLM-L6-v2 and `$MODEL_PYTHON` an environment with PyTorch and Transformers.

```bash
D=docs/ontology/m6/workstreams/semantic
python $D/score.py --work $WORK --split round2
python $D/baselines.py --work $WORK --split round2 --model $MODEL --model-python $MODEL_PYTHON
python $D/retrieval.py --work $WORK --dsn "$DSN" --splits test round2 --model $MODEL --model-python $MODEL_PYTHON
python $D/retrieval.py --work $WORK --dsn "$DSN" --latency --model $MODEL --model-python $MODEL_PYTHON
python $D/agreement.py --work $WORK --show
python $D/validate_ontology.py --ossie-schema ontology.json   # needs neverblink-linkml 0.19.3 and linkml 1.12.2
```

`score.py` and `baselines.py` always use the current rules. To repeat round 1 as first run, check out `b17b773`.

## Tests

```bash
python -m unittest discover -s tests       # 511 tests
scripts/test_postgres.sh                   # 274 tests, disposable PostgreSQL 17.11
```

Both suites pass. For this report the PostgreSQL suite ran in parallel parts, each with its own disposable database, instead of one long run.
