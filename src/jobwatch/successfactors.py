"""SuccessFactors careers sites through their public job feed, plus offline page candidates.

One monitored source per careers host, stored as the exact lower-case host name. The site publishes
every vacancy with its full text at ``https://<host>/sitemal.xml`` (SAP's own spelling). Checked on
1 January 2027 on 12 UK employers: 11 feeds were complete and one was larger than 40 MB.

* **Positive-only.** The feed states no total, so a missing vacancy is never treated as closed.
* **``g:expiration_date`` is not a deadline.** Every item in every feed checked carried the request date
  plus 30 days. It is dropped before evidence is stored, or every advert would change every day.
* The reader accepts only links on the configured host whose number equals the item's own ID.
"""
import hashlib
import html
import re
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

from . import workday
from .discovery.board_addresses import other_system
from .feeds import Posting, public_url, request_text

MAX_PAGE_BYTES = 2_000_000
REQUEST_VERSION = "successfactors:job-feed-v1"
MAX_FEED_BYTES = 16 * 1024 * 1024  # held in memory on a 2 GB server; the largest accepted feed seen was 6 MB
MAX_JOBS = 2000
HOST = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
JOB_PATH = re.compile(r"(?:/[^/]+)?/job/[^/]+/([0-9]{1,24})/?")
GOOGLE = "{http://base.google.com/ns/1.0}"
FIELDS = {"title": "title", "description": "description", "link": "link", "guid": "guid", GOOGLE + "id": "id",
          GOOGLE + "employer": "employer", GOOGLE + "location": "location",
          GOOGLE + "job_function": "job_function", GOOGLE + "salary": "salary"}
REQUIRED = ("title", "description", "link", "id", "location")


def address(url):
    """A route hint scoped to an exact host and, on shared hosts, a tenant."""
    if not public_url(url):
        raise ValueError("expected public HTTPS")
    parts = urlsplit(url)
    if parts.fragment or re.search(r"(?i)%2f|%5c|%00|(?:^|/)\.{1,2}(?:/|$)", parts.path):
        raise ValueError("ambiguous job path")
    if parts.query:
        fields = parse_qs(parts.query, keep_blank_values=True, max_num_fields=2)
        if (set(fields) == {"company", "jobId"} and other_system(url) == "successfactors"
                and all(len(v) == 1 for v in fields.values())
                and re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", fields["company"][0])
                and re.fullmatch(r"[0-9]{1,24}", fields["jobId"][0])):
            return parts.hostname, fields["company"][0], fields["jobId"][0]
    else:
        match = re.fullmatch(r"/job/[^/]+/([0-9]{1,24})/?", parts.path)
        if match:
            return parts.hostname, None, match[1]
    raise ValueError("unrecognised SuccessFactors route")


def inspect_page(url, body, *, scope):
    """Keep raw bytes with the receipt. Return only a candidate, even on a complete page."""
    host, tenant, number = address(url)
    if (host, tenant) != scope:
        raise ValueError("outside reviewed scope")
    if not isinstance(body, bytes) or len(body) > MAX_PAGE_BYTES:
        raise ValueError("invalid page size")
    job = workday.extract_job_posting(body.decode("utf-8-sig"))
    if not job:
        return None
    if "url" in job and address(job["url"]) != (host, tenant, number):
        raise ValueError("conflicting advertised URL")
    if not all(isinstance(job.get(field), str) and job[field].strip() for field in ("title", "description")):
        raise ValueError("incomplete posting")
    return {"url": url, "route": (host, tenant, number), "json_ld": job,
            "sha256": hashlib.sha256(body).hexdigest(), "absence_safe": False}

# Two-letter regions of the US, Canada and Australia that some sites print without a country.
REGIONS = frozenset("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH "
                    "OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR AB BC MB NB NL NS NT NU ON PE QC SK YT SA".split())


def country_of(location):
    """The country the site printed, as 'City, Region, CC, postcode', or '' when it is missing or ambiguous."""
    parts = [p.strip() for p in location.split(",") if p.strip()]
    if len(parts) > 1 and re.search(r"[0-9]", parts[-1]):
        parts.pop()  # postcode
    last = parts[-1] if parts else ""
    if last in ("GB", "United Kingdom"):
        return "United Kingdom"
    return last if re.fullmatch(r"[A-Z]{2}", last) and last not in REGIONS else ""


def feed_url(entry):
    board = entry.get("board")
    if (not isinstance(board, str) or not HOST.fullmatch(board) or entry.get("region", "global") != "global"
            or other_system("https://" + board + "/") == "successfactors"):
        raise ValueError("SuccessFactors board must be the employer's exact careers host")
    return f"https://{board}/sitemal.xml"


def validate_raw(entry, raw):
    """Return the native ID of one retained feed item, after checking its scope."""
    feed_url(entry)
    if (not isinstance(raw, dict) or not set(REQUIRED) <= set(raw) <= set(FIELDS.values())
            or not all(isinstance(v, str) for v in raw.values()) or not all(raw[k].strip() for k in REQUIRED)):
        raise ValueError("incomplete SuccessFactors feed item")
    url = raw["link"]
    parts = urlsplit(url) if public_url(url) else None
    match = JOB_PATH.fullmatch(parts.path) if parts else None
    if (not match or parts.hostname != entry["board"] or parts.query or parts.fragment
            or re.search(r"(?i)%2f|%5c|%00|/\.{1,2}(?:/|$)", parts.path)):
        raise ValueError("SuccessFactors job link is outside the configured host")
    if match[1] != raw["id"] or raw.get("guid", raw["id"]) != raw["id"]:
        raise ValueError("SuccessFactors job link and ID disagree")
    return match[1]


def successfactors_posting(entry, raw):
    number = validate_raw(entry, raw)
    location = raw["location"].strip()
    country = country_of(location)
    title = raw["title"].strip()
    suffix = f"({location})"
    if title.endswith(suffix) and title != suffix:  # the feed repeats the location after every title
        title = title[:-len(suffix)].strip()
    company = entry.get("company")
    if not isinstance(company, str) or not company.strip():
        raise ValueError("invalid company")
    return Posting(company, "successfactors", entry["board"], number, title, location, raw["link"],
                   html.unescape(raw["description"]), "", raw.get("salary", "").strip(), country,
                   (country,) if country else (), {}, raw,
                   raw.get("job_function", "").strip(), "", "")


def parse_feed(text):
    if not isinstance(text, str) or re.search(r"<!(?:DOCTYPE|ENTITY)", text, re.I):
        raise ValueError("SuccessFactors feed must be plain XML without a DTD")
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        raise ValueError("malformed SuccessFactors feed") from None
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise ValueError("unexpected SuccessFactors feed root")
    items = channel.findall("item")
    if len(items) > MAX_JOBS:
        raise ValueError("over-budget SuccessFactors feed")
    rows = []
    for item in items:
        row = {}
        for child in item:
            name = FIELDS.get(child.tag)
            if name is None or not (child.text or "").strip():
                continue
            if name in row:
                raise ValueError("repeated field in a SuccessFactors feed item")
            row[name] = child.text
        rows.append(row)
    return rows


def collect_successfactors(entry, *, get_text=request_text, stats=None):
    text = get_text(feed_url(entry), accept="application/rss+xml,application/xml,text/xml", max_bytes=MAX_FEED_BYTES)
    postings = [successfactors_posting(entry, row) for row in parse_feed(text)]
    if len({p.external_id for p in postings}) != len(postings):
        raise ValueError("duplicate SuccessFactors posting")
    if stats is not None:
        stats.update(source_records=len(postings), skipped_non_vacancies=0, coverage={
            "collection_contract": REQUEST_VERSION,
            "enumeration": {"method": "public_job_feed", "unique_ids": len(postings), "independently_verified": False},
            "absence": {"absence_safe": False, "basis": "feed_states_no_total"}})
    return postings
