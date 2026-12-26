"""Offline SuccessFactors candidates. Only explicitly supplied pages, no transport or routing."""
import hashlib
import re
from urllib.parse import parse_qs, urlsplit

from . import workday
from .discovery.board_addresses import other_system
from .feeds import public_url

MAX_PAGE_BYTES = 2_000_000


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
