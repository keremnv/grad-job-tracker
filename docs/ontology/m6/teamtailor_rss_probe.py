"""Inspect saved Teamtailor RSS pages without network or ingestion.

The documented RSS endpoint and offsets are established; exact provider XML
extensions and absence semantics are not. This probe intentionally recognises
only standard RSS core fields, does not produce canonical Posting records,
and never certifies a collection as absence-safe. Raw pages stay private.
"""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException

MAX_BYTES = 4 * 1024 * 1024
MAX_PAGES = 12
MAX_ITEMS = 400
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}\Z", re.ASCII)
JOB_PATH = re.compile(r"/jobs/\d+(?:-[^/?#]+)?/?\Z")
UNSAFE = re.compile(r"[\x00-\x20\x7f\\]|%0[0-9a-f]|%1[0-9a-f]|%7f|%5c", re.I)


@dataclass(frozen=True)
class SavedPage:
    offset: int
    body: bytes


def approved_advert(value, approved_host):
    if not isinstance(value, str) or len(value) > 2048 or UNSAFE.search(value):
        return False
    try:
        p = urlsplit(value)
        return (p.scheme == "https" and p.hostname == approved_host
                and p.username is None and p.password is None and p.port in (None, 443)
                and not p.query and not p.fragment and JOB_PATH.fullmatch(p.path) is not None
                and not re.search(r"%(?:2e|2f|25)", p.path, re.I))
    except ValueError:
        return False


def field(item, tag):
    children = item.findall(tag)
    if len(children) != 1 or len(children[0]) or not (children[0].text or "").strip():
        return None
    return children[0].text.strip()


def parse_page(page, host, per_page):
    result = {"offset": page.offset, "sha256": sha256(page.body).hexdigest(),
              "bytes": len(page.body), "status": "invalid", "item_count": 0,
              "field_tags": {}, "issues": {}, "candidate_ids": []}
    if len(page.body) > MAX_BYTES:
        result["issues"] = {"byte_limit": 1}
        return result
    try:
        root = fromstring(page.body, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (ParseError, DefusedXmlException, ValueError, UnicodeError):
        result["issues"] = {"unsafe_or_invalid_xml": 1}
        return result
    channels = root.findall("channel")
    if root.tag != "rss" or len(channels) != 1 or root.get("version") != "2.0":
        result["issues"] = {"unsupported_rss_shape": 1}
        return result
    items = channels[0].findall("item")
    result["item_count"] = len(items)
    if len(items) > per_page or len(items) > MAX_ITEMS:
        result["issues"] = {"item_limit": 1}
        return result
    result["status"] = "parsed"
    issues, fields = Counter(), Counter()
    for item in items:
        # Fields are inventoried by exact Clark notation (namespace URI + tag).
        # Never publish tag values, employer names or advert text.
        fields.update(child.tag for child in item)
        guid, title, link = (field(item, tag) for tag in ("guid", "title", "link"))
        if not guid or len(guid) > 256:
            issues["missing_or_ambiguous_guid"] += 1
        if not title:
            issues["missing_or_ambiguous_title"] += 1
        if not approved_advert(link, host):
            issues["unapproved_or_unrecognised_advert_url"] += 1
        if not field(item, "description"):
            issues["missing_or_nontext_description"] += 1
        if not field(item, "pubDate"):
            issues["missing_or_ambiguous_pubdate"] += 1
        if guid and len(guid) <= 256 and title and approved_advert(link, host):
            # This is a provisional candidate token, not an asserted stable identity.
            result["candidate_ids"].append(sha256(guid.encode("utf-8")).hexdigest())
    result["issues"] = dict(issues)
    result["field_tags"] = dict(fields)
    return result


def audit(pages, approved_host, *, per_page=100):
    if not HOST.fullmatch(approved_host) or type(per_page) is not int or not 1 <= per_page <= MAX_ITEMS:
        raise ValueError("explicit canonical host and bounded page size required")
    if not pages or len(pages) > MAX_PAGES or any(type(p.offset) is not int or p.offset < 0 for p in pages):
        raise ValueError("bounded positive list of saved pages required")
    parsed = [parse_page(p, approved_host, per_page) for p in pages]
    # The requested page size is an upper bound. A short page may be followed
    # by another request, including an empty page at the actual end offset.
    expected = 0
    contiguous = True
    for i, (page, result) in enumerate(zip(pages, parsed, strict=True)):
        if page.offset != expected or result["status"] != "parsed" or (i and not parsed[i-1]["item_count"]):
            contiguous = False
            break
        expected += result["item_count"]
    counts = Counter(i for r in parsed for i in r.pop("candidate_ids"))
    duplicate_count = sum(n-1 for n in counts.values() if n > 1)
    terminal = contiguous and parsed[-1]["item_count"] < per_page
    return {"pages": parsed, "page_size": per_page, "contiguous_offsets": contiguous,
            "candidate_occurrences": sum(counts.values()), "unique_candidate_tokens": len(counts),
            "duplicate_candidate_occurrences": duplicate_count, "terminal_short_page_observed": terminal,
            "absence_safe": False,
            "coverage_reason": "Saved slices do not prove current complete stable enumeration; positive candidates only."}


def read_bounded(path):
    with Path(path).open("rb") as file:
        body = file.read(MAX_BYTES+1)
    if len(body) > MAX_BYTES:
        raise ValueError("saved page exceeds limit")
    return body


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--approved-host", required=True)
    p.add_argument("--per-page", type=int, default=100)
    p.add_argument("--page", nargs=2, action="append", required=True, metavar=("OFFSET", "FILE"))
    a = p.parse_args()
    if len(a.page) > MAX_PAGES:
        p.error("too many pages")
    pages = [SavedPage(int(offset), read_bounded(path)) for offset, path in a.page]
    print(json.dumps(audit(pages, a.approved_host, per_page=a.per_page), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
