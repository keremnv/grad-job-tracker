"""Look for an employer's job board at addresses made from its name and website.

A guess only says where to look; the name is never evidence. A board counts as this employer's only when the
board's own page links to the employer's website. Nothing here writes, verifies or activates.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import re
import unicodedata
from urllib.parse import urlsplit

from jobwatch import feeds
from .board_addresses import from_url
from .directory_discovery import MAX_SITE_BYTES, _extract_official_website_from_hosted_html, _hosted_board_url
from .employer_seeds import site

PROVIDERS = ("ashby", "lever")  # both answer 404 for a missing board and name the employer's website in plain HTML
LEGAL = frozenset("ltd limited inc plc llc gmbh the".split())


@dataclass(frozen=True)
class Guess:
    provider: str
    board: str
    url: str
    status: str  # same_site, other_site, no_website, absent or unreadable
    website: str = ""
    quote: str = ""
    page_sha256: str = ""
    checked_at: datetime | None = None


def board_names(name, website):
    """Likely board names, most likely first: the name joined and hyphenated, then forms of the website's host."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    words = [w for w in re.findall(r"[a-z0-9]+", plain.replace("'", "").replace("&", " and ")) if w not in LEGAL]
    labels = (site(website) or "").split(".")
    names = ["".join(words), "-".join(words), labels[0], "".join(labels[:2]), ".".join(labels)]
    return [n for n in dict.fromkeys(names) if len(n) > 1 and feeds.BOARD.fullmatch(n)]


def check(provider, board, websites, *, get_bytes):
    """One page request. `websites` are this employer's own addresses; region is always global."""
    url = _hosted_board_url(provider, board, "global")
    status, body, final = get_bytes(url, max_bytes=MAX_SITE_BYTES, timeout=12, accept="text/html,*/*", allow_truncate=True)
    result = dict(provider=provider, board=board, url=url, page_sha256=sha256(body).hexdigest() if body else "", checked_at=datetime.now(timezone.utc))
    if status in (404, 410):
        return Guess(status="absent", **result)
    address = from_url(provider, final)
    if status != 200 or address is None or address.board.lower() != board.lower() or address.region != "global":
        return Guess(status="unreadable", **result)
    html = body.decode("utf-8", "replace")
    found = _extract_official_website_from_hosted_html(html)
    if not found:
        return Guess(status="no_website", **result)
    quote = found if found in html else found.replace("/", r"\/")
    same = site(found) in {site(w) for w in websites} - {None}
    return Guess(status="same_site" if same else "other_site", website=found, quote=quote if quote in html else "", **result)


def find_boards(name, website, *, get_bytes, hosts=(), providers=PROVIDERS):
    """Every guess with its outcome. Stops a provider at its first confirmed board or first unreadable answer."""
    if site(website) is None:
        raise ValueError("employer website required")
    out = []
    for provider in providers:
        for board in board_names(name, website):
            out.append(check(provider, board, (website, *("https://" + h + "/" for h in hosts)), get_bytes=get_bytes))
            if out[-1].status in ("same_site", "unreadable"):
                break
    return out
