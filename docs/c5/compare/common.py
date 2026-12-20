"""Shared data, splits and adverse-tie ranking for the C5 system comparison.

Public WDC-B Small only. Test queries, candidates and the designated-match
metric are exactly those of ../dataset/benchmark.py. The development split is
used only to choose among untrained systems; see README.md.
"""

import csv
import hashlib
import importlib.util
import io
import json
import zipfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
CUTOFFS = (1, 3, 5, 10, 50)


def benchmark_module():
    spec = importlib.util.spec_from_file_location(
        "c5_benchmark", HERE.parent / "dataset" / "benchmark.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load(archive):
    """Return the benchmark data plus a development split.

    A development query is a left record with a labelled validation positive
    that is not a test query. Its positives are all its labelled train and
    validation positives (validation left records also occur in train, so
    validation labels alone would count known matches as errors). Queries with
    any positive among the test targets are dropped, keeping development
    labels disjoint from test labels.
    """
    bm = benchmark_module()
    a, b, pos, neg, gold, report = bm.load(Path(archive))

    def rows(name):
        with zipfile.ZipFile(archive) as z:
            (member,) = [s for s in z.namelist() if s.endswith(f"/{name}.csv")]
            with z.open(member) as f:
                return list(
                    csv.DictReader(io.TextIOWrapper(f, encoding="utf-8", newline=""))
                )

    test_left = {i for i, j in gold}
    test_right = {j for i, j in gold}
    labelled = {}
    for name in ("train", "valid"):
        for x in rows(name):
            if int(x["label"]) == 1:
                labelled.setdefault(int(x["ltable_id"]), set()).add(int(x["rtable_id"]))
    queries = {
        int(x["ltable_id"]) for x in rows("valid") if int(x["label"]) == 1
    } - test_left
    # Offer copies: right records identical to the query record in every field
    # (title, brand, description, price). These are the same web offer listed
    # in both tables; 417 of the 500 test queries have one that is not the
    # designated match. The copy-neutral metric ignores them as candidates.
    fields = ("title", "brand", "description", "price")
    ta, tb = rows("tableA"), rows("tableB")
    by_record = {}
    for j, x in enumerate(tb):
        by_record.setdefault(tuple(x[f] for f in fields), []).append(j)

    def copies(i, positives):
        return [
            j
            for j in by_record.get(tuple(ta[i][f] for f in fields), [])
            if j not in positives
        ]

    dev = sorted(
        (i, sorted(labelled[i]), copies(i, labelled[i]))
        for i in queries
        if not labelled[i] & test_right
    )
    test_copies = [copies(i, {j}) for i, j in gold]
    return dict(
        a=a,
        b=b,
        pos=pos,
        neg=neg,
        gold=gold,
        dev=dev,
        test_copies=test_copies,
        report=report,
        bm=bm,
    )


def test_ranks(scores, gold):
    """Adverse-tie rank of each designated match (scores: queries x 5000)."""
    scores = np.asarray(scores)
    target = scores[np.arange(len(gold)), [j for i, j in gold]]
    return (scores >= target[:, None]).sum(1).astype(np.int32)


def neutral_ranks(scores, positives, neutral):
    """1 + candidates outside positives and offer copies scoring at or above
    the best positive (adverse ties)."""
    scores = np.asarray(scores)
    out = np.empty(len(positives), dtype=np.int32)
    for q, (ps, ns) in enumerate(zip(positives, neutral)):
        row = scores[q]
        best = row[ps].max()
        out[q] = (
            int((row >= best).sum())
            - int((row[ps] >= best).sum())
            - (int((row[ns] >= best).sum()) if ns else 0)
            + 1
        )
    return out


def all_ranks(test_scores, dev_scores, d):
    """Benchmark ranks, copy-neutral test ranks and development ranks."""
    out = dict(
        test_ranks=test_ranks(test_scores, d["gold"]),
        test_neutral_ranks=neutral_ranks(
            test_scores, [[j] for i, j in d["gold"]], d["test_copies"]
        ),
    )
    if dev_scores is not None:
        out["dev_ranks"] = neutral_ranks(
            dev_scores, [ps for i, ps, ns in d["dev"]], [ns for i, ps, ns in d["dev"]]
        )
    return out


def hits(ranks, cutoffs=CUTOFFS):
    ranks = np.asarray(ranks)
    return {k: int((ranks <= k).sum()) for k in cutoffs}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def save(out, name, record, test_scores=None):
    """Write <name>.json (ranks and metadata) and optionally test scores."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if test_scores is not None:
        np.save(out / f"{name}.test-scores.npy", np.asarray(test_scores))
    for key in ("test_ranks", "test_neutral_ranks", "dev_ranks"):
        if record.get(key) is not None:
            record[key] = [int(r) for r in record[key]]
            record[key.replace("ranks", "hits")] = hits(record[key])
    (out / f"{name}.json").write_text(json.dumps(record, indent=1))
    return record
