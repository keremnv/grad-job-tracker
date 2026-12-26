"""Shared helpers for the M6g entity-resolution evaluation. Offline only: files in, files out."""
from collections import defaultdict
import hashlib
import json
import os
import random
import re
import resource
import time
import unicodedata

SEED = 'm6g-er-v1'
LEGAL = frozenset('limited ltd plc llp llc inc incorporated corp corporation gmbh ag sa spa bv nv co company the and'.split())


def norm(s):
    return ' '.join(re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', s or '').casefold()))


def order(*parts):
    """Deterministic, content-independent ordering."""
    return hashlib.sha256(json.dumps([SEED, *map(str, parts)]).encode()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def write(path, value):
    """Private output: owner-readable, never overwritten."""
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as f:
        json.dump(value, f, indent=1, sort_keys=True, ensure_ascii=False)


def read(path):
    with open(path) as f:
        return json.load(f)


def grams(s, n=3):
    s = f'  {s}  '
    return {s[i:i + n] for i in range(len(s) - n + 1)} if s.strip() else set()


def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def core(name):
    """Employer name without legal form words. Never evidence of identity by itself."""
    w = [x for x in norm(name).split() if x not in LEGAL]
    return ' '.join(w) or norm(name)


def bootstrap(units, statistic, n=2000, seed=0):
    """Resample whole employers, not pairs. units: {employer: [row, ...]}. Returns point, low, high (95%)."""
    keys, rng = sorted(units), random.Random(seed)
    point = statistic([r for k in keys for r in units[k]])
    draws = []
    for _ in range(n):
        value = statistic([r for k in rng.choices(keys, k=len(keys)) for r in units[k]])
        if value is not None:
            draws.append(value)
    draws.sort()
    cut = lambda q: round(draws[min(len(draws) - 1, int(q * len(draws)))], 4) if draws else None
    return {'value': None if point is None else round(point, 4), 'low': cut(.025), 'high': cut(.975), 'employers': len(keys)}


def group(rows, key):
    out = defaultdict(list)
    for r in rows:
        out[key(r)].append(r)
    return out


class Meter:
    """Wall time, CPU time and peak memory of one step."""
    def __enter__(self):
        self.wall, self.cpu = time.perf_counter(), time.process_time()
        return self

    def __exit__(self, *exc):
        self.value = {'wall_s': round(time.perf_counter() - self.wall, 3), 'cpu_s': round(time.process_time() - self.cpu, 3),
                      'peak_rss_mb': round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)}
