"""Read-only audit of the pinned WDC-B Small archive. Usage: python -I data_audit.py wdc.zip"""

import collections
import csv
import hashlib
import io
import json
import sys
import zipfile

SHA = "78a18ef26866d0979a8d3d802b52e74cdfcd96c52ce97e04375c9f830a3c39d3"
path = sys.argv[1]
body = open(path, "rb").read()
assert hashlib.sha256(body).hexdigest() == SHA
z = zipfile.ZipFile(io.BytesIO(body))


def read(name, encoding):
    (m,) = [s for s in z.namelist() if s.endswith("/" + name + ".csv")]
    raw = z.read(m)
    return raw, list(csv.DictReader(io.StringIO(raw.decode(encoding), newline="")))


out = {}
raws = {}
t = {}
for n in ["tableA", "tableB", "train", "valid", "test"]:
    raws[n], t[n] = read(n, "utf-8")
out["non_ascii_bytes"] = {n: sum(b > 127 for b in r) for n, r in raws.items()}
out["crlf_in_tables"] = {n: raws[n].count(b"\r") for n in raws}
out["columns"] = {n: list(t[n][0].keys()) for n in t}
out["label_values"] = {
    n: dict(collections.Counter(x["label"] for x in t[n])) for n in ["train", "valid", "test"]
}
a, b = t["tableA"], t["tableB"]
ca = {int(x["id"]): x["cluster_id"] for x in a}
cb = {int(x["id"]): x["cluster_id"] for x in b}
out["cluster_overlap_A_B"] = len(set(ca.values()) & set(cb.values()))
dis = {}
for n in ["train", "valid", "test"]:
    c = collections.Counter()
    for x in t[n]:
        same = ca[int(x["ltable_id"])] == cb[int(x["rtable_id"])]
        c[f"label{x['label']}_samecluster{int(same)}"] += 1
    dis[n] = dict(c)
out["label_vs_cluster"] = dis
gold = [(int(x["ltable_id"]), int(x["rtable_id"])) for x in t["test"] if int(x["label"]) == 1]
left = {int(x["ltable_id"]) for x in t["test"]}
right = {int(x["rtable_id"]) for x in t["test"]}
train = [(int(x["ltable_id"]), int(x["rtable_id"]), int(x["label"])) for x in t["train"]]
kept = [(i, j, l) for i, j, l in train if i not in left and j not in right]
out["train_rows"] = len(train)
out["train_kept"] = len(kept)
# Text overlap between test query titles and titles used in training
qt = {a[i]["title"].strip().casefold() for i, _ in gold}
train_text = {a[i]["title"].strip().casefold() for i, _, _ in kept} | {
    b[j]["title"].strip().casefold() for _, j, _ in kept
}
out["test_query_titles_exactly_in_training_text"] = sum(
    a[i]["title"].strip().casefold() in train_text for i, _ in gold
)
gold_right_titles = [b[j]["title"].strip().casefold() for _, j in gold]
out["test_gold_right_titles_exactly_in_training_text"] = sum(x in train_text for x in gold_right_titles)
# Other right-table records sharing the gold record's cluster (other plausible matches)
bycluster = collections.Counter(cb.values())
out["gold_right_cluster_size_gt1"] = sum(bycluster[cb[j]] > 1 for _, j in gold)
out["gold_query_cluster_present_in_B_other_than_gold"] = sum(
    sum(1 for jj, c in cb.items() if c == ca[i] and jj != j) > 0 for i, j in gold
)
# Exact duplicate right titles (tie risk)
bt = collections.Counter(x["title"].strip() for x in b)
out["gold_right_title_duplicated_in_B"] = sum(bt[b[j]["title"].strip()] > 1 for _, j in gold)
out["empty_titles"] = {n: sum(not x["title"].strip() for x in t[n]) for n in ["tableA", "tableB"]}
lens = sorted(len(x["title"].split()) for x in a + b)
out["title_words_p50_p95_max"] = [lens[len(lens) // 2], lens[int(len(lens) * 0.95)], lens[-1]]
print(json.dumps(out, indent=1))
