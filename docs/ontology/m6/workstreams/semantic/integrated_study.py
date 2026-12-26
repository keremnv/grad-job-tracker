"""Offline counts only. Verify frozen inputs before scoring. No private records in stdout."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

from jobwatch.analysis import contracts, education, runtime
import score


def frozen(work):
    for line in Path(__file__).with_name("frozen.sha256").read_text().splitlines():
        digest, name = line.split()
        if hashlib.sha256((work / name).read_bytes()).hexdigest() != digest:
            raise ValueError("changed input " + name)


def education_counts(docs):
    contract = contracts.check_model(contracts.ontology(), education.cas_analysis.typesystem())["qualification"]
    totals = Counter()
    reasons = Counter()
    for d in docs:
        if not d["kept"] or not d["is_current"] or d["status"] != "listed":
            continue
        p = {"text":d["text"], "status":"projected" if d["text"] else "empty_content",
             "blocks":[dict(begin=b, end=e, kind=k, headings=h, ordinal=i, field_path="/x", html_path="")
                       for i, (b,e,k,h) in enumerate(d["blocks"])]}
        result = education.mapped(p, education.annotate(p), contract, runtime.DEFAULT_GRADES)
        ready = [c for c in result["candidates"] if not c["review_reasons"]]
        totals.update({"versions":1, "claims":len(ready), "with_claim":bool(ready),
                       "with_grade":any("classification_code" in c["detail"] for c in ready),
                       "with_review":bool(result["unresolved"] or len(ready) < len(result["candidates"])),
                       "employer_held_out":d["split"]=="test"})
        # Diagnostic counts overlap. Count each reason once per listing and measure
        # wording on the unresolved statements separately from the listing totals.
        reasons.update({why for item in result["unresolved"] for why in item["reason"].split(",")})
        for item in result["unresolved"]:
            wording = item["proposed_detail"]["wording"]
            block = p["blocks"][item["evidence"][0]["block_ordinal"]]
            context = p["text"][block["begin"]:block["end"]]
            totals.update({"unresolved_statements": 1, "no_local_cue": not education.CUE.search(wording),
                           "contains_or": bool(re.search(r"\bor\b", wording, re.I)),
                           "grade_mentions": bool(education.GRADE.search(wording)),
                           "context_only_complexity": bool(education.COMPLEX.search(context)) and
                               not education.COMPLEX.search(wording)})
        for item in result["candidates"] + result["unresolved"]:
            for span in item["evidence"]:
                if span["exact_quote"] != d["text"][span["start_offset"]:span["end_offset"]]:
                    raise ValueError("wrong quote")
                totals["checked_spans"] += 1
    return {**totals, "review_reasons_by_version": dict(reasons)}


def main(work):
    frozen(work)
    docs = [json.loads(line) for line in (work / "projected.jsonl").open()]
    print("Education", education_counts(docs))
    print("Eligible review worklist", sum(d["kept"] and d["is_current"] and d["status"] == "listed" for d in docs))
    for split in ("test", "round2"):
        sample = json.loads((work / f"sample-{split}.json").read_text())
        labels = {r["doc"]: r for r in json.loads((work / f"labels-{split}.json").read_text())}
        rows = score.compare(sample, labels, lambda d: score.predictions(d)[0])
        print(split, score.summary(rows)["all"])
    # Count text reuse across employer partitions. Distinct employers can still use the same template.
    groups = {}
    for d in docs:
        normal = re.sub(r"\s+", " ", d["text"].lower()).strip()
        if normal:
            groups.setdefault(normal, set()).add(d["split"])
    print("texts shared between development and test", sum(len(v)>1 for v in groups.values()))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
