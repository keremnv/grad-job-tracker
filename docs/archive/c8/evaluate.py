"""Evaluate a single marked mention per window. No writes to Job Watch."""

import calendar
import collections
import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

from prep import group

months = {v.lower(): i for i, v in enumerate(calendar.month_name) if i}
month = "(" + "|".join(months) + ")"
day = r"(\d{1,2})(?:\s*(?:st|nd|rd|th))?"
year = r"(?:,?\s+((?:19|20)\d{2}))?\b"
date = re.compile(
    r"\b(?:"
    + day
    + r"\s+(?:of )?"
    + month
    + "|"
    + month
    + r"\s+"
    + day
    + r"(?:\s+(?:st|nd|rd|th))?\s*(?=,|\b))"
    + year,
    re.I,
)


def parse(s):
    m = date.search(s)
    if not m:
        return "none"
    a, b, c, d, y = m.groups()
    try:
        iso = datetime.date(
            int(y or 2000), months[(b or c).lower()], int(a or d)
        ).isoformat()
    except ValueError:
        return "review"
    return iso if y else iso[5:]


def predict(s, arm):
    before, right = s.lower().split(" |", 1)
    if re.match(r"2[:.][12]\b", right):
        return "grade"
    if arm == "nearest":
        return parse(right)
    if re.search(r"\b(?:offer|task) *$", before) or right.startswith("deadlines"):
        return "none"
    if (
        re.search(r"\bno$", before)
        and "rolling basis" in right
        or "ongoing basis" in right
    ):
        return "rolling"
    if arm == "revised":
        if re.search(r"\b(?:placement only|internship only)\b", before):
            return "review"
        if re.search(r"\b(?:no|do not use|don't have a set|don’t have a set)$", before):
            return "no_fixed"
        scope = re.split(r"\b(?:benefits|salary|pay range)\b", right, 1)[0]
        if re.search(r"\b(?:except|unless|depending on)\b", scope):
            return "review"
    elif re.search(r"\b(?:except|unless|depending on)\b", right):
        return "review"
    if "open" in right:
        close = re.search(r"\bclose[s]?\s+(?:on\s+)?(?:the\s+)?(?=\d)", right)
        if not close:
            return "none"
        right = right[close.end() :]
    if "before the advertised" in before:
        return "none"
    return parse(right)


def kind(y):
    if y[0].isdigit():
        return "full" if len(y) == 10 else "partial"
    return y


def score(rows, labels):
    expected = {
        h: (v, int(n))
        for h, v, n in (line.split() for line in Path(labels).read_text().splitlines())
    }
    data = group(rows)
    assert len(data) == len(expected)
    print(
        "records",
        len(set(x[1] for x in rows)),
        "employers",
        len(set(x[0] for x in rows)),
    )
    for arm in ("nearest", "context", "revised"):
        counts = collections.Counter()
        for i, ((company, s), ids) in enumerate(data.items()):
            y, n = expected[hashlib.sha256(s.encode()).hexdigest()]
            assert n == len(ids)
            p = predict(s, arm)
            counts[kind(y), y == p] += 1
            counts["weighted", y == p] += n
            if y != p:
                print(i, y, p)
        print(arm, counts)


if __name__ == "__main__":
    score(json.loads(Path(sys.argv[1]).read_text()), sys.argv[2])
