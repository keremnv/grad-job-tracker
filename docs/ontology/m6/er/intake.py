"""Read the recruitment cycle stated in a title or an explicit start phrase. Unknown stays unknown.

A cycle is a (year, part) pair: part is a season, a month or None. A closing date is never a cycle: the same
listing can have its closing date moved, so it is not evidence of a new intake.
"""
import re

MONTHS = {m: i for i, names in enumerate(('january jan', 'february feb', 'march mar', 'april apr', 'may', 'june jun', 'july jul', 'august aug',
                                          'september sept sep', 'october oct', 'november nov', 'december dec'), 1) for m in names.split()}
SEASONS = {'spring': 'spring', 'summer': 'summer', 'autumn': 'autumn', 'fall': 'autumn', 'winter': 'winter',
           'q1': 'q1', 'q2': 'q2', 'q3': 'q3', 'q4': 'q4'}
SEASON_OF = {12: 'winter', 1: 'winter', 2: 'winter', 3: 'spring', 4: 'spring', 5: 'spring', 6: 'summer', 7: 'summer', 8: 'summer',
             9: 'autumn', 10: 'autumn', 11: 'autumn'}
QUARTER = {'q1': {1, 2, 3}, 'q2': {4, 5, 6}, 'q3': {7, 8, 9}, 'q4': {10, 11, 12}}
WORD = '|'.join(sorted([*MONTHS, *SEASONS], key=len, reverse=True))
YEAR = r"(?:20[2-3]\d|(?<=['’])[2-3]\d)"
RANGE = re.compile(r'\b(20[2-3]\d)\s*[/–-]\s*(20)?([2-3]\d)\b')
PART_YEAR = re.compile(rf"\b((?:{WORD})(?:\s*(?:/|or|and|&|,|-|–)\s*(?:{WORD}))*)\.?\s*(?:intake|start|cohort)?\s*,?\s*['’]?({YEAR})\b", re.I)
YEAR_PART = re.compile(rf'\b({YEAR})\s*[-–,|]?\s*((?:{WORD})(?:\s*(?:/|or|and|&|,)\s*(?:{WORD}))*)\b', re.I)
LONE = re.compile(rf'\b{YEAR}\b')
GRADUATING = re.compile(r'\b(?:grad(?:uation|uating)?\s*(?:year|date|in)|class of)\b', re.I)


def cycles(text):
    """Set of (year, part). A range such as 2026/27 is one academic cycle, kept as its own part."""
    out, rest = set(), text or ''
    for m in RANGE.finditer(rest):
        out.add((int(m[1]), 'academic'))
    rest = RANGE.sub(' ', rest)
    for pattern, y, p in ((PART_YEAR, 2, 1), (YEAR_PART, 1, 2)):
        for m in pattern.finditer(rest):
            year = int(m[y]) if len(m[y]) == 4 else 2000 + int(m[y])
            for w in re.findall(WORD, m[p].lower()):
                out.add((year, SEASONS.get(w) or MONTHS[w]))
        rest = pattern.sub(' ', rest)
    for m in LONE.finditer(rest):
        year = int(m[0]) if len(m[0]) == 4 else 2000 + int(m[0])
        if not any(y == year for y, _ in out):
            out.add((year, None))
    return frozenset(out)


def compatible(a, b):
    """Could two stated cycles be the same intake?"""
    (y, p), (z, q) = a, b
    if 'academic' in (p, q):
        if p == q:
            return y == z
        year, (other, part) = (y, b) if p == 'academic' else (z, a)
        return other == year or other == year + 1 and (part is None or part in ('spring', 'summer', 'q1', 'q2') or isinstance(part, int) and part < 9)
    if y != z:
        return False
    if p is None or q is None or p == q:
        return True
    months = lambda x: {x} if isinstance(x, int) else QUARTER.get(x) or {m for m, s in SEASON_OF.items() if s == x}
    return bool(months(p) & months(q))


def compare(left, right):
    """same: every stated cycle has a counterpart. different: none can agree. partial: overlapping sets. unknown: one side states nothing."""
    a, b = cycles(left), cycles(right)
    if not a or not b:
        return 'unknown'
    if bool(GRADUATING.search(left)) != bool(GRADUATING.search(right)):
        return 'unknown'                                     # A graduation year on one side is not a start year on the other.
    hits = [(x, y) for x in a for y in b if compatible(x, y)]
    if not hits:
        return 'different'
    full = {x for x, _ in hits} == a and {y for _, y in hits} == b
    vague = any((x[1] is None) != (y[1] is None) for x, y in hits)
    return 'partial' if not full or vague and len(a | b) > 2 else 'same'


def strip(title):
    """Title without cycle words: the programme part."""
    t = RANGE.sub(' ', title or '')
    for p in (PART_YEAR, YEAR_PART, LONE):
        t = p.sub(' ', t)
    return ' '.join(w for w in re.findall(r'[^\W_]+', t.casefold()) if w not in ('intake', 'start', 'cohort', 'starting'))
