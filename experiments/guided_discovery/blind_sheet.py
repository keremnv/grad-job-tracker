"""Blind second-annotation sheet and agreement report (all files PRIVATE).

make: collect candidate opportunities from the captures, independent of the rule labels:
  every link or page whose URL looks like a posting (annotate.is_posting_url), every link whose
  anchor uses early-career wording whatever its URL, and every captured page carrying JSON-LD
  JobPosting. Group them by opportunity key, keep up to three evidence snippets per key, and
  write a shuffled sheet with no rule verdicts (sheet.tsv), one line per key with its best evidence
  (the posting page itself when captured), plus a hidden key map (key.json). Both strata are
  random samples: keys with early-career wording (--early) and without it (--negatives).
score: read the annotator's labels (labels.tsv: item, label in pos/amb/neg/notposting, note) and
  report agreement with the rule labels from annotated.json: counts only, no text.
"""

import argparse
import json
import random
import re
from collections import defaultdict
from pathlib import Path

from jevcrawl.segment.blocks import segment_html
from jevcrawl.segment.links import canonical_url

from annotate import EARLY, is_posting_url, jsonld_postings, key_for, page_text, slug_words

CANDIDATE = re.compile(rf"(?:{EARLY.pattern})|\b(?:associate|new grads?|rotational|academy|scheme|programme|program)\b", re.I)


def make(a):
    rng = random.Random(a.seed)
    groups = [e["group"] for e in json.loads(a.employers.read_text())]
    items = defaultdict(lambda: dict(evidence=[], group=None))
    for group in groups:
        site = json.loads((a.captures / "captures" / group / "annotated.json").read_text())
        for rec in site["records"]:
            if rec["state"] == "failed" or "file" not in rec:
                continue
            html = (a.captures / rec["file"]).read_bytes().decode("utf8", "replace")
            final = rec["final"]
            posts = jsonld_postings(html)
            if posts or is_posting_url(final):
                h1, body = page_text(html)
                loc = " ".join(json.dumps(p.get("jobLocation", ""))[:200] for p in posts)
                it = items[(group, key_for(final))]
                it["group"] = group
                it["evidence"].append(dict(kind="page", title=(h1 or rec.get("title", ""))[:140], url=final,
                                           text=f"{loc} {body}"[:700]))
                continue
            if rec["state"] not in ("ok", "partial"):
                continue
            page = segment_html(html, canonical_url(rec["url"]), final_url=final)
            for link in page.links:
                posting = is_posting_url(link.url)
                if not posting and not CANDIDATE.search(link.text or ""):
                    continue
                it = items[(group, key_for(link.url))]
                it["group"] = group
                if len(it["evidence"]) < 6:
                    it["evidence"].append(dict(kind="row" if posting else "link", title=(link.text or "")[:140],
                                               url=link.url, text=(link.context or "")[:300]))
    early, rest = [], []
    for k, it in items.items():
        text = " ".join(e["title"] + " " + slug_words(e["url"]) for e in it["evidence"])
        (early if CANDIDATE.search(text) else rest).append(k)
    if a.exclude:
        used = {(v["group"], v["key"]) for v in json.loads(a.exclude.read_text()).values()}
        early, rest = [k for k in early if k not in used], [k for k in rest if k not in used]
    early.sort(); rest.sort()
    chosen = rng.sample(early, min(a.early, len(early))) + rng.sample(rest, min(a.negatives, len(rest)))
    rng.shuffle(chosen)
    sheet, key = [], {}
    for i, k in enumerate(chosen):
        it = items[k]
        ev = sorted(it["evidence"], key=lambda e: (e["kind"] != "page", -len(e["text"])))
        seen, keep = set(), []
        for e in ev:
            sig = (e["title"], e["text"][:120])
            if sig not in seen:
                seen.add(sig)
                keep.append(e)
        item = f"I{i:04d}"
        key[item] = dict(group=k[0], key=k[1], stratum="early" if k in early else "sample")
        e = keep[0]
        url = e["url"].split("://", 1)[-1][:150]
        sheet.append("\t".join([item, e["kind"], e["title"], url, " ".join(e["text"].split())[:a.chars]]))
    (a.out / "sheet.tsv").write_text("item\tkind\ttitle\turl\ttext\n" + "\n".join(sheet) + "\n")
    (a.out / "key.json").write_text(json.dumps(key, indent=1))
    print(len(chosen), "items:", min(a.early, len(early)), "of", len(early), "with early-career wording,",
          min(a.negatives, len(rest)), "of", len(rest), "without")


def rule_labels(captures, groups):
    out = {}
    for group in groups:
        site = json.loads((captures / "captures" / group / "annotated.json").read_text())
        for rec in site["records"]:
            for k in rec.get("targets", []):
                out[(group, k)] = "pos"
            for k in rec.get("ambiguous", []):
                out.setdefault((group, k), "amb")
    return out


def score(a):
    key = json.loads((a.out / "key.json").read_text())
    labels = {}
    for line in (a.out / "labels.tsv").read_text().splitlines()[1:]:
        if line.strip():
            item, label, *_ = line.split("\t")
            labels[item] = label.strip()
    groups = sorted({v["group"] for v in key.values()})
    rules = rule_labels(a.captures, groups)
    pairs = []
    for item, v in key.items():
        if item in labels:
            pairs.append((v["stratum"], rules.get((v["group"], v["key"]), "neg"), labels[item], v["group"]))
    conf = defaultdict(int)
    for _, r, h, _ in pairs:
        conf[f"rule={r} second={h}"] += 1
    tp = sum(r == "pos" and h == "pos" for _, r, h, _ in pairs)
    fp = sum(r == "pos" and h != "pos" for _, r, h, _ in pairs)
    fn = sum(r != "pos" and h == "pos" for _, r, h, _ in pairs)
    n = len(pairs)
    po = sum((r == "pos") == (h == "pos") for _, r, h, _ in pairs) / n
    pr, ph = sum(r == "pos" for _, r, _, _ in pairs) / n, sum(h == "pos" for _, _, h, _ in pairs) / n
    pe = pr * ph + (1 - pr) * (1 - ph)
    by_group = defaultdict(lambda: [0, 0])
    for _, r, h, g in pairs:
        by_group[g][0] += r == "pos"
        by_group[g][1] += h == "pos"
    ids = {g: f"E{i + 1:02d}" for i, g in enumerate(e["group"] for e in json.loads(a.employers.read_text()))}
    out = dict(items=n, unlabelled=len(key) - n, confusion=dict(conf), rule_precision=tp / (tp + fp) if tp + fp else None,
               rule_recall=tp / (tp + fn) if tp + fn else None, kappa_pos=(po - pe) / (1 - pe) if pe < 1 else None,
               positives_by_employer={ids.get(g, g): dict(rule=v[0], second=v[1]) for g, v in sorted(by_group.items()) if any(v)})
    print(json.dumps(out, indent=1))
    if a.report:
        a.report.write_text(json.dumps(out, indent=1) + "\n")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=("make", "score"))
    p.add_argument("--captures", type=Path, required=True)
    p.add_argument("--employers", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True, help="private annotation folder")
    p.add_argument("--early", type=int, default=200, help="sampled keys with early-career wording")
    p.add_argument("--negatives", type=int, default=40, help="sampled keys without it")
    p.add_argument("--chars", type=int, default=260, help="evidence characters per item")
    p.add_argument("--seed", type=int, default=2112)
    p.add_argument("--report", type=Path)
    p.add_argument("--exclude", type=Path, help="key.json of an earlier sample: draw a fresh holdout")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    make(a) if a.command == "make" else score(a)


if __name__ == "__main__":
    main()
