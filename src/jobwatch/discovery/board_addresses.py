"""Deterministic, exact ATS address parsing. Hints, not identity verification."""
from dataclasses import dataclass
import re
from urllib.parse import parse_qs, urlsplit

from jobwatch import feeds, workday

PROVIDERS = ("greenhouse", "ashby", "lever", "workable", "workday", "smartrecruiters")
# Job systems seen on employers' sites that nothing here can collect. A name for review: never a board, a source or an identity.
OTHER_SYSTEMS = {
    "teamtailor.com": "teamtailor", "successfactors.com": "successfactors", "successfactors.eu": "successfactors", "pinpointhq.com": "pinpoint",
    "oraclecloud.com": "oracle", "taleo.net": "taleo", "icims.com": "icims", "avature.net": "avature", "eightfold.ai": "eightfold",
    "bamboohr.com": "bamboohr", "dayforcehcm.com": "dayforce", "personio.com": "personio", "personio.de": "personio", "recruitee.com": "recruitee",
    "breezy.hr": "breezy", "csod.com": "cornerstone", "jobvite.com": "jobvite", "zohorecruit.com": "zoho_recruit", "zohorecruit.eu": "zoho_recruit",
    "tal.net": "oleeo", "hibob.com": "hibob", "harri.com": "harri", "webitrent.com": "itrent", "hr-manager.net": "hr_manager", "naturalhr.net": "natural_hr",
}
VENDOR_PAGES = frozenset("www support help blog status docs developers api cdn assets app".split())


@dataclass(frozen=True)
class BoardAddress:
    provider: str
    board: str
    region: str = "global"

    @property
    def key(self):
        return f"{self.provider}:{self.board.lower()}"


def from_url(provider, url, *, posting=False):
    """Accept known provider URL layouts; never infer company from a name or generic host.

    A posting path must identify its board. In particular Workable /j/<id> is
    not a board address. Workday's tenant, instance and site are all required.
    """
    if provider not in PROVIDERS or not feeds.public_url(url):
        return None
    u = urlsplit(url)
    parts = u.path.strip("/").split("/")
    host = u.hostname
    board = None
    region = "global"
    if provider == "workday":
        if parts[-1] == "apply" and len(parts) > 3:
            parts, url = parts[:-1], url.rstrip("/").removesuffix("/apply")  # a job's own application form
        m = re.fullmatch(r"([a-z0-9][a-z0-9-]{0,62})\.(wd[0-9]{1,3})\.myworkdayjobs\.com", host)
        if not m:
            return None
        if parts and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]):
            parts = parts[1:]
        if not parts:
            return None
        board = ".".join((*m.groups(), parts[0]))
        try:
            site = workday.parse_board(board)
            if posting:
                workday.job_link(url, site)
            elif len(parts) == 2 and parts[1] in ("userHome", "login"):
                pass  # candidate sign-in page of an exactly named career site
            elif len(parts) != 1:
                # A directory can itself hold a posting URL; validate it.
                workday.job_link(url, site)
        except ValueError:
            return None
    elif provider == "greenhouse":
        hosts = {
            "boards.greenhouse.io": "global", "job-boards.greenhouse.io": "global",
            "boards.eu.greenhouse.io": "eu", "job-boards.eu.greenhouse.io": "eu",
        }
        api = {"boards-api.greenhouse.io": "global", "boards-api.eu.greenhouse.io": "eu"}
        if host in api:
            region = api[host]
            if len(parts) in (3, 4) and parts[:2] == ["v1", "boards"] and parts[3:] in ([], ["jobs"]) and not posting:
                board = parts[2]
        elif host in hosts:
            region = hosts[host]
            if parts in (["embed", "job_board"], ["embed", "job_board", "js"]) and not posting:
                values = parse_qs(u.query).get("for", [])
                board = values[0] if len(values) == 1 else None
            elif len(parts) == 3 and parts[1] == "jobs" and re.fullmatch(r"[0-9]+", parts[2]):
                board = parts[0]
            elif not posting and len(parts) == 1:
                board = parts[0]
        elif posting:
            for (slug, reg), pattern in feeds.CUSTOM_GREENHOUSE_URLS.items():
                if pattern.fullmatch(url):
                    board, region = slug, reg
                    break
    elif provider in ("ashby", "lever"):
        if provider == "ashby" and host == "api.ashbyhq.com" and parts[:2] == ["posting-api", "job-board"] and not posting:
            parts, host = parts[2:], "jobs.ashbyhq.com"
        hosts = ({"jobs.ashbyhq.com": "global"} if provider == "ashby" else
                 {"jobs.lever.co": "global", "jobs.eu.lever.co": "eu"})
        if provider == "lever" and host in ("api.lever.co", "api.eu.lever.co") and parts[:2] == ["v0", "postings"] and not posting:
            parts, host = parts[2:], host.replace("api.", "jobs.")
        if host in hosts:
            region = hosts[host]
            if len(parts) == 3 and parts[-1] in ("apply", "application"):
                parts = parts[:-1]
            if provider == "ashby" and len(parts) == 3 and parts[1] == "form" and not posting:
                parts = parts[:1]  # an employer's general application form names its board
            if len(parts) == 2 or (not posting and len(parts) == 1):
                board = parts[0]
    elif provider == "workable" and host == "apply.workable.com":
        if len(parts) in (3, 4) and parts[1] == "j" and (len(parts) == 3 or parts[-1] == "apply"):
            board = parts[0]
        elif len(parts) == 1 and not posting and parts[0] != "j":
            board = parts[0]
    elif provider == "workable":
        # The older form names the board in the host; other hosts of the service have no numbered jobs.
        m = re.fullmatch(r"([a-z0-9][a-z0-9-]{0,62})\.workable\.com", host)
        if m and len(parts) in (2, 4) and parts[0] == "jobs" and parts[1].isdecimal() and parts[2:] in ([], ["candidates", "new"]):
            board = m[1]
    elif provider == "smartrecruiters":
        if host in ("jobs.smartrecruiters.com", "www.smartrecruiters.com", "careers.smartrecruiters.com"):
            if len(parts) == 2 and re.fullmatch(r"[0-9]+(?:-[^/]+)?", parts[1]):
                board = parts[0]
            elif not posting and (len(parts) == 1 or len(parts) == 2 and host.startswith("careers.")):
                board = parts[0]  # careers.smartrecruiters.com/Company/part-of-company
        elif not posting and host == "api.smartrecruiters.com":
            if len(parts) == 4 and parts[:2] == ["v1", "companies"] and parts[3] == "postings":
                board = parts[2]
    if not board or not feeds.BOARD.fullmatch(board):
        return None
    return BoardAddress(provider, board, region)


def from_any_url(url):
    """The board a URL addresses on any supported provider, or None."""
    return next((a for a in (from_url(p, url) for p in PROVIDERS) if a is not None), None)


def other_system(url):
    """The unsupported job system that hosts this address, or None. The vendor's own pages do not count."""
    host = (urlsplit(url).hostname or "") if feeds.public_url(url) else ""
    if host == "harri.com":
        return "harri"  # employers are paths there, not hosts
    for suffix, system in OTHER_SYSTEMS.items():
        if host.endswith("." + suffix) and host.removesuffix("." + suffix) not in VENDOR_PAGES:
            return system
    return None


def from_registration(row):
    provider = (row.get("provider_hint") or "").lower()
    if provider not in PROVIDERS:
        return None
    if row.get("posting_url"):
        # Do not fall back to a possibly unrelated inventory hint.
        return from_url(provider, row["posting_url"], posting=True)
    for value in (row.get("board_url"), row.get("board_hint")):
        parsed = from_url(provider, value)
        if parsed:
            return parsed
    # Slug-only inventory rows cannot disambiguate EU/global on GH or Lever.
    # Workday and the other providers require a syntactically complete slug.
    slug = row.get("board_hint") or ""
    if provider == "workday":
        try:
            workday.parse_board(slug)
            return BoardAddress(provider, slug)
        except ValueError:
            return None
    if provider in ("ashby", "workable", "smartrecruiters") and feeds.BOARD.fullmatch(slug):
        return BoardAddress(provider, slug)
    return None
