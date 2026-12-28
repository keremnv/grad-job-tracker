import collections
import html
import re


def norm(x):
    return " ".join(html.unescape(html.unescape(x)).split())


def group(rows):
    d = collections.defaultdict(list)
    for company, key, x in rows:
        m = min(
            re.finditer(
                r"deadline|closing date|applications? close\b|apply by\b|\b2[:.][12]\b",
                x,
                re.I,
            ),
            key=lambda m: abs(m.start() - 100),
        )
        s = norm(x[: m.start()])[-30:] + " |" + norm(x[m.start() :])[:169]
        d[company, s].append(key)
    return d
