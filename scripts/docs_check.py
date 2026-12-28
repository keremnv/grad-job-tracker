"""Fail on broken relative links in Markdown or documents missing from docs/README.md.

Run: python scripts/docs_check.py
"""
import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r'(?<!!)\[[^\]\n]*\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)')
SKIP = {'.git', '.venv', 'node_modules', '.local-reports', 'data', 'reports', 'build', '.terraform'}


def documents(root):
    return sorted(p for p in root.rglob('*.md') if not SKIP & set(p.relative_to(root).parts[:-1]))


def targets(path):
    text = re.sub(r'^(```|~~~).*?^\1', '', path.read_text(encoding='utf-8'), flags=re.S | re.M)
    for raw in LINK.findall(text):
        if not re.match(r'[a-z][a-z0-9+.-]*:|#|//', raw, re.I):
            yield raw, (path.parent / unquote(raw.split('#')[0].split('?')[0])).resolve()


def problems(root=ROOT):
    root = root.resolve()
    found = [f'{p.relative_to(root)}: broken link {raw}'
             for p in documents(root) for raw, target in targets(p) if not target.exists()]
    index = root / 'docs/README.md'
    listed = {t for _, t in targets(index)}
    archive = root / 'docs/archive/README.md'
    if archive.exists():
        listed |= {t for _, t in targets(archive)}
    # A folder's README stands for the other documents in that folder.
    covered = {t.parent for t in listed if t.name == 'README.md'} - {root / 'docs', root / 'docs/archive', root}
    for p in documents(root / 'docs'):
        if p not in listed | {index, archive} and not covered & set(p.parents):
            found.append(f'{p.relative_to(root)}: not listed in docs/README.md or docs/archive/README.md')
    return found


if __name__ == '__main__':
    issues = problems()
    print('\n'.join(issues) or 'Documentation links and index are complete.')
    sys.exit(bool(issues))
