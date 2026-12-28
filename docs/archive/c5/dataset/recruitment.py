"""Assemble a private continuity dataset and a separate cross-board review queue."""

import hashlib
import itertools
import json
import re
import sys
from collections import Counter
from pathlib import Path


def words(s):
    return set(re.findall(r"\w+", (s or "").casefold()))


def similarity(x, y):
    a, b = words(x), words(y)
    return len(a & b) / max(1, len(a | b))


def write(out, name, records):
    with (out / name).open("w") as f:
        for item in records:
            print(json.dumps(item, sort_keys=True), file=f)


def fields(row):
    return dict(title=row[2], location=row[3])


def build(data, boards, out):
    assert len({k for k, h in data}) == len(data)
    out.mkdir(parents=True, exist_ok=False)
    members = {}
    counts = Counter()
    candidates = []
    reviews = []
    for k, h in data:
        assert (
            h
            and len({r[1] for r in h}) == 1
            and all(h[i][0] <= h[i + 1][0] for i in range(len(h) - 1))
        )
        for i, (x, y) in enumerate(zip(h, h[1:])):
            counts["adjacent"] += 1
            if x[2:] == y[2:]:
                counts["unchanged"] += 1
                continue
            if x[2:4] == y[2:4]:
                counts["description_only"] += 1
                continue
            if x[0] == y[0]:
                counts["ambiguous_order"] += 1
                continue
            tag = (
                "location_only"
                if x[2] == y[2]
                else ("same_body" if x[4] and x[4] == y[4] else "inspect")
            )
            counts[tag] += 1
            members.setdefault(y[1], 0)
            members[y[1]] += 1
            candidates.append(
                dict(
                    key=k,
                    transition=i,
                    company=y[1],
                    before=fields(x),
                    after=fields(y),
                    reason=tag,
                    at=y[0],
                )
            )
    # One fold per employer, greedily balance eligible transitions.
    totals = [0] * 5
    mapping = {}
    for company, n in sorted(members.items(), key=lambda v: (-v[1], v[0])):
        f = totals.index(min(totals))
        totals[f] += n
        mapping[company] = f
    # Keep all distractors, including keys without changed versions.
    for k, h in data:
        company = h[0][1]
        mapping.setdefault(
            company, int(hashlib.sha256(company.encode()).hexdigest(), 16) % 5
        )
    for record in candidates:
        record["fold"] = mapping[record["company"]]
        record["label"] = (
            "weak_continuity" if record["reason"] == "same_body" else "unreviewed"
        )
        reviews.append(
            dict(**record, relation="listing_continuity", verdict=None, evidence=None)
        )
        pool = []
        for other, hist in data:
            if other == record["key"] or hist[0][1] != record["company"]:
                continue
            prev = next((r for r in reversed(hist) if r[0] < record["at"]), None)
            if prev is None:
                continue
            similarity_title = similarity(prev[2], record["after"]["title"])
            if not similarity_title:
                continue
            score = similarity_title + 0.15 * similarity(
                prev[3], record["after"]["location"]
            )
            pool.append((score, other, prev))
        # Different keys are potential duplicates. Never auto-label negatives.
        if pool:
            _, other, prev = max(pool)
            reviews.append(
                dict(
                    key=record["key"],
                    transition=record["transition"],
                    other=other,
                    company=record["company"],
                    before=fields(prev),
                    after=record["after"],
                    fold=record["fold"],
                    at=record["at"],
                    reason="near_other_key",
                    relation="same_opportunity",
                    verdict=None,
                    evidence=None,
                )
            )
            counts["near_other_key"] += 1
    links = []
    for a, b in itertools.combinations(boards, 2):
        if a[0] == b[0]:
            continue
        if (
            re.fullmatch(r"\d+(?:-\d+)?", a[1])
            and a[1].split("-")[0] == b[1].split("-")[0]
        ):
            links.append(
                dict(
                    left=a[:4],
                    right=b[:4],
                    same_title=a[2] == b[2],
                    same_body=a[5] == b[5],
                    relation="same_opportunity",
                    verdict=None,
                    evidence=None,
                )
            )
    counts.update(
        cross_board=len(links),
        same_title=sum(x["same_title"] for x in links),
        same_body_across_boards=sum(x["same_body"] for x in links),
        histories=len(data),
        versions=sum(len(h) for k, h in data),
        distinct_changed_keys=len({x["key"] for x in candidates}),
        companies=len(mapping),
    )
    write(out, "continuity.jsonl", candidates)
    write(out, "review.jsonl", reviews)
    write(out, "boards.jsonl", links)
    (out / "folds.json").write_text(json.dumps(mapping, sort_keys=True))
    report = dict(
        counts=counts,
        fold_sizes=totals,
        snapshot_sha256=hashlib.sha256(
            json.dumps([data, boards], sort_keys=True).encode()
        ).hexdigest(),
    )
    (out / "manifest.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    print(
        build(
            json.loads(Path(sys.argv[1]).read_text()),
            json.loads(Path(sys.argv[2]).read_text()),
            Path(sys.argv[3]),
        )
    )
