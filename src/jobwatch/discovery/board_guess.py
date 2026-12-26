"""Likely job-board addresses for an employer, from its name and website. A name only says where to look; it is never evidence."""
import re
import unicodedata

from jobwatch import feeds
from .employer_seeds import site

LEGAL = frozenset("ltd limited inc plc llc llp gmbh the".split())
GENERIC = LEGAL | frozenset("uk group holdings company co international services technology technologies".split())


def _words(name, dropped):
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return [w for w in re.findall(r"[a-z0-9]+", plain.replace("'", "").replace("&", " and ")) if w not in dropped]


def board_names(name, website):
    """Likely board names, most likely first: the name joined and hyphenated, then forms of the website's domain."""
    words = _words(name, LEGAL)
    labels = (site(website) or "").split(".")
    names = ["".join(words), "-".join(words), labels[0], "".join(labels[:2]), ".".join(labels)]
    return [n for n in dict.fromkeys(names) if len(n) > 1 and feeds.BOARD.fullmatch(n)]


def board_keys(name, website):
    """Names for searching a list of boards that exist, without punctuation. Looser than `board_names`, because a search costs no request."""
    keys = [*board_names(name, website), "".join(_words(name, GENERIC))]
    return list(dict.fromkeys(k for k in (re.sub(r"[^a-z0-9]", "", n) for n in keys) if len(k) > 1))
