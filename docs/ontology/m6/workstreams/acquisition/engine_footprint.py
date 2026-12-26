"""Memory, start-up and code size of each engine arm. One site per fresh process, as a scheduled run would be; every 14th saved site.

  engine_footprint.py PRIVATE_SITES_DIR...
"""
import ast
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

from replay_engines import ARMS, HERE, ROOT

FOCUSED, HTTP, ROBOTS = (ROOT / 'src/jobwatch/discovery' / n for n in ('focused.py', 'focused_http.py', 'robots.py'))


def lines(path, *names):
    """Code lines, without blanks, comments and docstrings, of a file or of the named functions and classes in it."""
    text = path.read_text()
    tree, source = ast.parse(text), text.splitlines()
    nodes = [tree] if not names else [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name in names]
    keep = set()
    for n in nodes:
        keep |= set(range(getattr(n, 'lineno', 1), (getattr(n, 'end_lineno', None) or len(source)) + 1))
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and ast.get_docstring(n) is not None:
            keep -= set(range(n.body[0].lineno, n.body[0].end_lineno + 1))
    return sum(1 for i in keep if source[i - 1].strip() and not source[i - 1].strip().startswith('#'))


def one(arm, path):
    began = time.perf_counter()
    p = subprocess.run([sys.executable, str(HERE / 'replay_engines.py'), '--one', arm, str(path)], capture_output=True, text=True, cwd=ROOT, check=True)
    return arm, json.loads(p.stdout.splitlines()[-1])['peak_mb'], time.perf_counter() - began


def main():
    files = sorted(f for d in sys.argv[1:] for f in Path(d).glob('*.pickle'))[::14]
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda w: one(*w), [(a, f) for f in files for a in ARMS]))
    print('sites', len(files))
    for arm in ARMS:
        mb, s = [r[1] for r in rows if r[0] == arm], [r[2] for r in rows if r[0] == arm]
        print(f'{arm:9} peak MB median {statistics.median(mb):.0f} highest {max(mb):.0f} | whole process seconds median {statistics.median(s):.2f}')
    print('code lines M6e:', {'Crawler (engine and domain steps)': lines(FOCUSED, 'Crawler'), 'HostPacer': lines(HTTP, 'HostPacer'),
                              'Robots': lines(ROBOTS), 'PublicTransport and address checks': lines(HTTP, 'PublicTransport', 'resolve_public', 'url_identity')})
    print('code lines policy arm:', {'whole arm without its replay runner': lines(HERE / 'scrapy_policy_arm.py') - lines(HERE / 'scrapy_policy_arm.py', 'run'),
                                     'still imported from M6e': 'Page parser, address rules, scorer, page_key, Robots'})


if __name__ == '__main__':
    main()
