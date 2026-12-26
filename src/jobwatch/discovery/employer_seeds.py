"""Local, bounded employer registrations. No fetching, identity verification or activation.

Adapters preserve only public, relevant input fields; the exact projected JSON is
retained, not represented as the original downloaded file or as an HTTP capture.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

REVISION = "employer-seeds-v1"
DATASET_KINDS = ("stapply_postings", "ats_companies", "gender_pay_gap", "govuk_orgs")
KINDS = (*DATASET_KINDS, "posting", "manual", "agent", "focused_crawl")
MAX_RECORD_BYTES = 65536
MAX_FILE_BYTES = 1024 * 1024 * 1024
EARLY_CAREER = re.compile(
    r"\b(?:graduates?|grad|interns?|internships?|industrial placement|student placement|"
    r"placement student|placement year|year in industry|undergraduate|summer analyst|"
    r"spring week|off[- ]cycle|early careers?)\b", re.I
)
NOT_EARLY_CAREER = re.compile(
    r"\b(?:graduate recruit\w*|graduate school|graduate admissions?|postgraduate|"
    r"recruiter|recruitment manager|early careers? (?:manager|partner|lead|advis\w*)|"
    r"internship (?:manager|coordinat\w*))\b", re.I
)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def name_key(name):
    # No legal suffix stripping, transliteration or fuzzy equivalence.
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def public_url(value):
    if not isinstance(value, str) or not value or len(value) > 4096:
        return None
    if any(ch.isspace() or ord(ch) < 32 or ch in "<>\\" for ch in value):
        return None
    try:
        uri = urlsplit(value)
        if (uri.scheme not in ("http", "https") or not uri.hostname
                or uri.username is not None or uri.password is not None
                or uri.fragment or uri.port not in (None, 80, 443)):
            return None
        # This is a syntactic hint only. Never pass the value to a fetcher.
        return value
    except ValueError:
        return None


def host(value):
    value = public_url(value)
    return urlsplit(value).hostname.removeprefix("www.").lower() if value else None


# Endings with two labels, and services where each subdomain is somebody else's site. Country endings such as co.uk or com.sg follow a rule instead.
SECOND_LEVEL = frozenset("ac co com edu go gob gov gouv ne net or org".split())
SUFFIXES = frozenset("""ltd.uk plc.uk me.uk nhs.uk sch.uk police.uk uk.com eu.com github.io gitlab.io pages.dev netlify.app vercel.app webflow.io
    framer.website framer.app wixsite.com squarespace.com wordpress.com blogspot.com notion.site myshopify.com carrd.co azurewebsites.net herokuapp.com
    web.app firebaseapp.com hs-sites.com substack.com weebly.com teamtailor.com""".split())


def site(value):
    """The registered domain of a website: careers.example.co.uk and corporate.example.co.uk are both example.co.uk."""
    parts = (host(value) or "").split(".")
    keep = 3 if ".".join(parts[-2:]) in SUFFIXES or len(parts[-1]) == 2 and parts[-2:-1] and parts[-2] in SECOND_LEVEL else 2
    return ".".join(parts[-keep:]) if len(parts) >= keep else None


def same_website(a, b):
    """The one comparison for identity decisions: the same host, or a domain and its own subdomain.

    Stricter than equal `site()`: two siblings, such as one.host.example and two.host.example, may belong to
    different customers of a hosting service that SUFFIXES does not list. They go to the owner instead.
    """
    a, b = host(a), host(b)
    if not a or not b:
        return False
    parent, child = sorted((a, b), key=len)
    return a == b or child.endswith("." + parent) and site("https://" + parent + "/") is not None


GENERIC_NAME_WORDS = frozenset("""inc ltd llc llp plc gmbh group the and company co corp corporation capital technologies technology tech labs lab ai hq
    careers jobs job board uk global limited holdings partners international io app hiring""".split())


def name_fits_website(website, board, name=""):
    """Could this website plausibly be the named employer's own? A hint against aggregators, never proof."""
    flat = lambda text: re.sub("[^a-z0-9]", "", text.lower())
    label = flat((site(website) or "").split(".")[0])
    slug = flat(board)
    if len(label) < 3:
        return False
    if label == slug or len(label) >= 4 and label in slug or len(slug) >= 4 and slug in label:
        return True
    words = [w for w in re.split("[^a-z0-9]+", f"{board} {name}".lower()) if len(w) >= 4 and w not in GENERIC_NAME_WORDS]
    full = "".join(w for w in re.split("[^a-z0-9]+", name.lower()) if w not in GENERIC_NAME_WORDS)
    return any(w in label for w in words) or len(full) >= 4 and (full in label or label in full)


def _text(value):
    return value if isinstance(value, str) else ""


def _field(row, name):
    return _text(row.get(name))


def _project(row, fields):
    # Use an allowlist; avoid accidentally retaining personal names, contact
    # details or full adverts. Caller still controls source permission.
    return {key: row[key] for key in fields if isinstance(row.get(key), str)}


@dataclass(frozen=True)
class Candidate:
    kind: str
    source_uri: str
    snapshot_sha256: str
    row_locator: str
    observed_at: datetime
    source_record: dict
    name_field: str
    website_field: str | None = None
    identifier_field: str | None = None
    identifier_namespace: str | None = None
    identifier_value: str | None = None
    posting_url: str | None = None
    board_url: str | None = None
    provider_hint: str | None = None
    board_hint: str | None = None
    uk_posting: bool = False
    early_career_title: bool = False

    def __post_init__(self):
        if self.kind not in KINDS or not public_url(self.source_uri):
            raise ValueError("invalid registration source")
        if not re.fullmatch(r"[0-9a-f]{64}", self.snapshot_sha256):
            raise ValueError("snapshot digest required")
        if not self.row_locator or len(self.row_locator) > 512 or "\0" in self.row_locator:
            raise ValueError("invalid row locator")
        if not isinstance(self.observed_at, datetime) or self.observed_at.utcoffset() is None:
            raise ValueError("explicit timezone-aware observation time required")
        if not self.name or len(self.name) > 512 or "\0" in self.name:
            raise ValueError("invalid employer name")
        if (not all(isinstance(k, str) and isinstance(v, str) for k, v in self.source_record.items())
                or len(self.payload) > MAX_RECORD_BYTES
                or any("\0" in v for v in self.source_record.values())):
            raise ValueError("oversized or invalid projected record")
        if self.identifier_value and not (self.identifier_field and self.identifier_namespace):
            raise ValueError("incomplete identifier")
        if self.early_career_title and not self.uk_posting:
            raise ValueError("early-career title signal requires UK posting")

    @property
    def name(self):
        return _field(self.source_record, self.name_field).strip()

    @property
    def website_hint(self):
        return public_url(_field(self.source_record, self.website_field))

    @property
    def payload(self):
        return canonical(self.source_record)

    @property
    def registration_id(self):
        return digest([REVISION, self.kind, self.source_uri, self.snapshot_sha256,
                       self.row_locator, self.observed_at.astimezone(timezone.utc).isoformat(),
                       hashlib.sha256(self.payload).hexdigest()])


def candidate_from_row(kind, row, *, source_uri, snapshot_sha256, row_locator, observed_at):
    """Return a candidate, or None for irrelevant/missing source rows.

    All dataset keys are explicit. GOV.UK organisation page URLs are not
    employer website claims; a pay-gap report URL is likewise not a homepage.
    """
    params = dict(kind=kind, source_uri=source_uri, snapshot_sha256=snapshot_sha256,
                  row_locator=row_locator, observed_at=observed_at)
    if kind in ("stapply_postings", "posting"):
        record = _project(row, ("company", "company_website", "country_iso", "location",
                                "title", "ats_type", "url", "is_stale"))
        if _field(record, "country_iso").upper() != "GB" or row.get("is_stale") is True or _field(record, "is_stale").lower() == "true":
            return None
        title = _field(record, "title")
        kw = dict(name_field="company", website_field="company_website",
                  posting_url=public_url(record.get("url")), provider_hint=record.get("ats_type"),
                  uk_posting=True, early_career_title=bool(EARLY_CAREER.search(title)
                                                         and not NOT_EARLY_CAREER.search(title)))
    elif kind == "ats_companies":
        record = _project(row, ("name", "ats", "slug", "url"))
        kw = dict(name_field="name", board_url=public_url(record.get("url")),
                  provider_hint=record.get("ats"), board_hint=record.get("slug"))
    elif kind == "gender_pay_gap":
        record = _project(row, ("EmployerName", "CurrentName", "EmployerId", "CompanyNumber",
                                "SicCodes", "EmployerSize", "PostCode", "CompanyLinkToGPGInfo"))
        number = _field(record, "CompanyNumber").strip().upper()
        kw = dict(name_field="CurrentName" if _field(record, "CurrentName").strip() else "EmployerName")
        if re.fullmatch(r"[A-Z0-9]{8}", number) and number not in ("00000000",):
            kw.update(identifier_field="CompanyNumber", identifier_namespace="uk.companies_house",
                      identifier_value=number)
    elif kind == "govuk_orgs":
        record = _project(row, ("title", "content_id", "web_url", "format"))
        details = row.get("details")
        if isinstance(details, dict):
            record.update({"details." + k: v for k, v in
                           _project(details, ("slug", "govuk_status", "content_id")).items()})
        kw = dict(name_field="title")
        # The organisations API nests content_id in details; content API records have it at the top.
        for field in ("content_id", "details.content_id"):
            try:
                value = str(UUID(_field(record, field)))
            except ValueError:
                continue
            # An identifier of a GOV.UK organisation record, not a legal ID.
            kw.update(identifier_field=field, identifier_namespace="gov.uk.organisation_content",
                      identifier_value=value)
            break
    elif kind in ("manual", "agent", "focused_crawl"):
        fields=("name", "website", "provider", "board", "board_url", "evidence_quote")
        if kind=="focused_crawl":
            fields+=("discovery_outcome_id","parent_document_id")
        record = _project(row, fields)
        kw = dict(name_field="name", website_field="website", board_url=public_url(record.get("board_url")),
                  provider_hint=record.get("provider"), board_hint=record.get("board"))
    else:
        raise ValueError("unknown registration kind")
    if not _field(record, kw["name_field"]).strip():
        return None
    return Candidate(source_record=record, **params, **kw)


def dataset_candidates(path, kind, *, source_uri, observed_at, limit=500, start_after=0, expected_sha256=None):
    """Read a local CSV or GOV.UK JSON snapshot, without network calls.

    The input is the supplied file (including a prepared CSV export if used).
    Its digest describes that file, not an unavailable upstream Parquet file.
    A limit bounds accepted candidates per call; resume after the last returned
    record number using start_after and expected_sha256 (same file and observation time).
    """
    if (kind not in DATASET_KINDS or type(limit) is not int or not 1 <= limit <= 500
            or type(start_after) is not int or start_after < 0):
        raise ValueError("dataset kind and 1..500 candidate limit required")
    if start_after and not expected_sha256:
        raise ValueError("resume requires original snapshot digest")
    path = Path(path)
    # Read in chunks, and check the file identity again before yielding rows;
    # no silently changing digest/source record pairs.
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size > MAX_FILE_BYTES:
            raise ValueError("input file exceeds bounded import size")
        h = hashlib.sha256()
        size = 0
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_FILE_BYTES:
                raise ValueError("input file exceeds bounded import size")
            h.update(chunk)
        sha = h.hexdigest()
        if expected_sha256 is not None and sha != expected_sha256:
            raise ValueError("snapshot differs from expected digest")
        stream.seek(0)
        import io
        wrapper = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
        if kind == "govuk_orgs":
            if size > 16 * 1024 * 1024:
                raise ValueError("GOV.UK JSON exceeds bounded input size")
            data = json.load(wrapper)
            rows = data if isinstance(data, list) else data.get("results") if isinstance(data, dict) else None
            if not isinstance(rows, list):
                raise ValueError("expected organisation list/results")
        else:
            rows = csv.DictReader(wrapper)
            if not rows.fieldnames or len(rows.fieldnames) != len(set(rows.fieldnames)):
                raise ValueError("missing or duplicate CSV fields")
            required = {"stapply_postings": {"company", "country_iso", "title"},
                        "gender_pay_gap": {"EmployerName"}, "ats_companies": {"name", "ats"}}
            if not required[kind] <= set(rows.fieldnames):
                raise ValueError("unexpected CSV schema")
        result = []
        for i, row in enumerate(rows, 1):
            if i <= start_after:
                continue
            if not isinstance(row, dict) or None in row:
                raise ValueError("malformed dataset row")
            item = candidate_from_row(kind, row, source_uri=source_uri, snapshot_sha256=sha,
                                      row_locator=f"record:{i}", observed_at=observed_at)
            if item is not None:
                result.append(item)
            if len(result) == limit:
                break
        # Re-hash the same descriptor before returning, to reject concurrent edits.
        wrapper.detach()
        stream.seek(0)
        check = hashlib.sha256()
        verified_size = 0
        while chunk := stream.read(1024 * 1024):
            verified_size += len(chunk)
            if verified_size > size:
                raise ValueError("dataset changed during import")
            check.update(chunk)
        if check.hexdigest() != sha:
            raise ValueError("dataset changed during import")
    return result


def submission(kind, row, *, source_uri, observed_at):
    """Public evidence submitted manually/by an agent, not a site capture."""
    if kind not in ("manual", "agent", "posting"):
        raise ValueError("expected submission kind")
    return candidate_from_row(kind, row, source_uri=source_uri,
                              snapshot_sha256=digest(row), row_locator="submission:1",
                              observed_at=observed_at)
