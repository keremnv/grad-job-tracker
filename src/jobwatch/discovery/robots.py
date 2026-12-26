"""RFC 9309 robots rules for one crawler name. Unreadable files are refused, never guessed.

urllib.robotparser is not used: it drops rules after a blank line, keeps only the first
`*` group, and does not recognise a group naming this crawler with a version.
"""
import re

UNRESERVED = re.compile(r'[A-Za-z0-9._~-]')


def _canonical(text):
    """One spelling per path: decode escaped unreserved characters, escape non-ASCII, upper-case hex."""
    text = ''.join(c if c.isascii() else ''.join('%%%02X' % b for b in c.encode()) for c in text)

    def fix(m):
        c = chr(int(m[1], 16))
        return c if UNRESERVED.fullmatch(c) else '%' + m[1].upper()
    return re.sub(r'%([0-9A-Fa-f]{2})', fix, text)


def _matches(pattern, path):
    """Anchored at the start; `*` is any run of characters, a final `$` is the end. Linear time per piece."""
    end = pattern.endswith('$')
    first, *rest = (pattern[:-1] if end else pattern).split('*')
    if not path.startswith(first):
        return False
    if not rest:
        return not end or path == first
    at = len(first)
    for piece in rest[:-1] if end else rest:
        found = path.find(piece, at)
        if found < 0:
            return False
        at = found + len(piece)
    return not end or len(path) - len(rest[-1]) >= at and path.endswith(rest[-1])


class Robots:
    """`allowed(path)` for the merged groups naming `agent`, otherwise the merged `*` groups."""

    def __init__(self, text, agent):
        groups, agents, open_agents = [], [], False
        for line in re.split(r'\r\n|\r|\n', text):
            name, colon, value = line.split('#', 1)[0].partition(':')
            name, value = name.strip().lower(), value.strip()
            if not colon or name not in ('user-agent', 'allow', 'disallow', 'crawl-delay', 'request-rate'):
                continue
            if name == 'user-agent':
                if not open_agents:
                    agents, open_agents = [], True
                    groups.append((agents, []))
                token = re.match(r'\*|[A-Za-z_-]*', value)[0].lower()
                agents.append(token)
            else:
                open_agents = False
                if groups:
                    groups[-1][1].append((name, value))
        for wanted in (agent.lower(), '*'):
            chosen = [rules for names, rules in groups if wanted in names]
            if chosen:
                break
        rules = [r for group in chosen for r in group]
        self.rules = [(_canonical(v), n == 'allow') for n, v in rules if n in ('allow', 'disallow') and v]
        self.request_rate = any(n == 'request-rate' for n, _ in rules)
        delays = [float(v) for n, v in rules if n == 'crawl-delay' and re.fullmatch(r'\d+(\.\d+)?', v)]
        self.crawl_delay = max(delays, default=None)

    def allowed(self, path):
        """Longest matching rule wins; an equally long allow beats a disallow."""
        path = _canonical(path or '/')
        hits = [(len(p), allow) for p, allow in self.rules if _matches(p, path)]
        return max(hits)[1] if hits else True
