"""Workday career sites through published standards only.

Enumeration uses the per-site ``siteMap.xml`` that Workday advertises in ``robots.txt``;
vacancy evidence uses the server-rendered schema.org ``JobPosting`` JSON-LD on each job page.
Optional exact-site posting leads supplement sitemap enumeration; each must independently yield
first-party JobPosting evidence. No undocumented Workday API is called.

Source identity
---------------
One monitored source per *(tenant, instance, career site)*, stored as the board
``tenant.wdN.Site`` and served from ``https://tenant.wdN.myworkdayjobs.com/Site``.
Nothing here is tenant-specific. A tenant may expose several career sites, and each one is
a separate source. A vacancy's posting key is ``workday:tenant.wdn.site:<posting id>``,
where the posting id is the final ``_``-separated segment of the job URL (e.g. ``163351-1``).
The same requisition can be listed on several sites. Each listing stays a separate,
source-grounded posting, and ``extra_fields.workday.cross_site_key``
(``workday:<tenant>:<requisition id>``) links them for research and de-duplication.

Three properties are recorded separately and never conflated
-------------------------------------------------------------
* **Enumeration completeness.** Whether the sitemap is known to list every vacancy.
  Workday sitemaps have been observed to stop at 100 URLs (Lloyds LBG_Careers listed 100 of
  109 jobs; NVIDIA 100 of 2,000), so a sitemap at the cap is ``at_known_cap_possibly_truncated``.
  Below the cap it is ``below_known_cap_unverified``: plausible, but no independent total is
  consulted.
* **Vacancy evidence completeness**, per posting. ``complete`` when the JobPosting carries a
  title, description, location and ``datePosted``; otherwise ``partial``, with the missing
  fields named.
* **Absence safety.** Always false. A vacancy missing from a sitemap is never treated as closed;
  collection is positive-only.

``validThrough`` is kept as a structured source date (``source_dates.validThrough``). It is the
JobPosting's validity end, not relabelled as an application deadline.
"""
from __future__ import annotations

from collections import Counter
import html
import json
import re
import time
from typing import NamedTuple
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

from .feeds import FeedUnavailable, HTTPStatusError, Posting, _identity, _meta, _text, public_url

REQUEST_VERSION = 'workday:sitemap-jsonld-early-careers-v3'
MAX_DATASET_LEADS = 50
WORKDAY_BOARD = re.compile(r'([a-z0-9][a-z0-9-]{0,62})\.(wd[0-9]{1,3})\.([A-Za-z0-9][A-Za-z0-9_-]{0,127})')
SITEMAP_KNOWN_CAP = 100
MAX_SITEMAP_BYTES = 4 * 1024 * 1024
MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_JOBS = 1000
DETAIL_PAUSE_S = 2.0
# Ten different tenants answered HTTP 429 on 1 January 2027. The cause is not proven, but fewer requests is the
# safe response, so a large site is not read in full.
# Above MAX_PAGES jobs, only pages whose address names an early-career role are opened, up to the same bound.
MAX_PAGES = 40
EARLY_CAREER = re.compile(r'\b(?:graduates?|grads?|early[ -]careers?|entry[ -]level|junior|trainee)\b', re.I)
# Positive-only tolerance: at most max(2, 10%) of enumerated job pages may be unavailable or
# malformed before the whole collection fails (a systemic block must never look like a board).
UNAVAILABLE_TOLERANCE_FRACTION = 0.10
UNAVAILABLE_TOLERANCE_MIN = 2
EVIDENCE_FIELDS = ('title', 'description', 'jobLocation', 'datePosted')
RAW_KEYS = frozenset({'job_url', 'sitemap_url', 'json_ld'})
LEAD_RAW_KEYS = frozenset({'job_url', 'registration_id', 'json_ld'})
_SITEMAP_NS = '{http://www.sitemaps.org/schemas/sitemap/0.9}'
_LOCALE = re.compile(r'[a-z]{2}-[A-Z]{2}')
_LD_JSON = re.compile(r'<script\b[^>]*\btype\s*=\s*["\']application/ld\+json["\'][^>]*>(.*?)</script\s*>', re.I | re.S)
_REQUISITION = re.compile(r'[A-Za-z0-9_.-]{1,64}')


class WorkdaySite(NamedTuple):
    tenant: str
    instance: str
    site: str

    @property
    def host(self) -> str:
        return f'{self.tenant}.{self.instance}.myworkdayjobs.com'

    @property
    def base_url(self) -> str:
        return f'https://{self.host}/{self.site}'

    @property
    def sitemap_url(self) -> str:
        return f'{self.base_url}/siteMap.xml'


def parse_board(board) -> WorkdaySite:
    match = WORKDAY_BOARD.fullmatch(board) if isinstance(board, str) else None
    if not match:
        raise ValueError('Workday board must be tenant.wdN.CareerSite')
    return WorkdaySite(*match.groups())


def job_link(value, site: WorkdaySite) -> tuple[str, str]:
    """Validate a job URL against its configured career site; return (url, posting id)."""
    if not isinstance(value, str) or not public_url(value):
        raise ValueError('invalid Workday job URL')
    u = urlsplit(value)
    if u.hostname != site.host or u.query or u.fragment or u.port not in (None, 443):
        raise ValueError('Workday job URL does not match the configured tenant host')
    parts = u.path.strip('/').split('/')
    if any(unquote(p) in ('.', '..', '') or '/' in unquote(p) or '\\' in unquote(p) for p in parts):
        raise ValueError('invalid Workday job path')
    if parts and _LOCALE.fullmatch(parts[0]):
        parts = parts[1:]
    if len(parts) not in (3, 4) or parts[0].lower() != site.site.lower() or parts[1] != 'job':
        raise ValueError('Workday job URL does not match the configured career site')
    slug = parts[-1]
    if '_' not in slug:
        raise ValueError('Workday job URL lacks a posting identifier')
    return value, _identity(slug.rsplit('_', 1)[1])


def parse_sitemap(text: str, site: WorkdaySite) -> tuple[dict[str, str], int]:
    """Return ({posting id: job URL}, count of sitemap URLs that are not job pages)."""
    if not isinstance(text, str) or re.search(r'<!(?:DOCTYPE|ENTITY)', text, re.I):
        raise ValueError('Workday sitemap must be plain XML without a DTD')
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        raise ValueError('malformed Workday sitemap') from None
    if root.tag == _SITEMAP_NS + 'sitemapindex':
        raise ValueError('Workday sitemap index is unsupported; refusing a partial enumeration')
    if root.tag != _SITEMAP_NS + 'urlset':
        raise ValueError('unexpected Workday sitemap root element')
    jobs: dict[str, str] = {}
    non_job = 0
    for entry in root.findall(_SITEMAP_NS + 'url'):
        loc = (entry.findtext(_SITEMAP_NS + 'loc') or '').strip()
        try:
            url, posting_id = job_link(loc, site)
        except ValueError:
            non_job += 1
            continue
        if posting_id in jobs and jobs[posting_id] != url:
            raise ValueError('Workday sitemap lists conflicting URLs for one posting identifier')
        jobs[posting_id] = url
    return jobs, non_job


def _candidates(value):
    if isinstance(value, list):
        for item in value:
            yield from _candidates(item)
    elif isinstance(value, dict):
        if isinstance(value.get('@graph'), list):
            yield from _candidates(value['@graph'])
        types = value.get('@type')
        if types == 'JobPosting' or (isinstance(types, list) and 'JobPosting' in types):
            yield value


def extract_job_posting(page: str) -> dict | None:
    """Return the page's single schema.org JobPosting object, None if absent."""
    found = []
    for block in _LD_JSON.findall(page or ''):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue  # unrelated or broken ld+json block; JobPosting presence decides
        found.extend(_candidates(data))
    if not found:
        return None
    if any(json.dumps(f, sort_keys=True) != json.dumps(found[0], sort_keys=True) for f in found[1:]):
        raise ValueError('page carries several different JobPosting objects')
    return found[0]


def evidence_completeness(job_posting: dict) -> tuple[str, list[str]]:
    missing = [f for f in EVIDENCE_FIELDS if not job_posting.get(f)]
    return ('complete' if not missing else 'partial'), missing


def _plain(value, name, required=False) -> str:
    text = _text(value, name, required)
    return html.unescape(text).strip() if text else ''


def _country(value) -> str:
    if isinstance(value, dict):
        value = value.get('name')
    return html.unescape(value).strip() if isinstance(value, str) else ''


def _locations(value) -> tuple[list[str], list[str]]:
    places = value if isinstance(value, list) else [value] if value is not None else []
    locations, countries = [], []
    for place in places:
        if not isinstance(place, dict):
            raise ValueError('invalid JobPosting jobLocation')
        address = place.get('address') or {}
        if not isinstance(address, dict):
            raise ValueError('invalid JobPosting address')
        country = _country(address.get('addressCountry'))
        parts = [_plain(address.get(k), k) for k in ('addressLocality', 'addressRegion')] + [country]
        joined = ', '.join(dict.fromkeys(p for p in parts if p))
        if joined:
            locations.append(joined)
        if country:
            countries.append(country)
    return locations, countries


def requisition_id(job_posting: dict) -> str | None:
    ident = job_posting.get('identifier')
    value = ident.get('value') if isinstance(ident, dict) else None
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    return value if isinstance(value, str) and _REQUISITION.fullmatch(value) else None


def comparable_job_url(value):
    """Job URL without the optional locale and with a lower-case site, so two routes to one posting compare equal."""
    if not isinstance(value, str) or not public_url(value):
        return value
    u = urlsplit(value)
    parts = u.path.strip('/').split('/')
    if _LOCALE.fullmatch(parts[0]):
        parts = parts[1:]
    return u._replace(path='/' + '/'.join([*(p.lower() for p in parts[:1]), *parts[1:]])).geturl()


def validate_raw_route(raw, site):
    if not isinstance(raw, dict):
        raise ValueError('invalid Workday evidence')
    if set(raw) == RAW_KEYS and raw['sitemap_url'] == site.sitemap_url:
        pass
    elif set(raw) == LEAD_RAW_KEYS and isinstance(raw['registration_id'], str) and re.fullmatch(r'[0-9a-f]{64}', raw['registration_id']):
        pass
    else:
        raise ValueError('invalid Workday enumeration provenance')
    return job_link(raw['job_url'], site)


def dataset_leads(entry, site):
    rows = entry.get('workday_leads', [])
    if not isinstance(rows, list) or len(rows) > MAX_DATASET_LEADS:
        raise ValueError('invalid Workday lead plan')
    result = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'registration_id', 'url'}:
            raise ValueError('invalid Workday lead')
        raw = {'job_url': row['url'], 'registration_id': row['registration_id'], 'json_ld': {}}
        url, pid = validate_raw_route(raw, site)
        if pid in result:
            raise ValueError('duplicate Workday lead identity')
        result[pid] = (url, row['registration_id'])
    return result


def workday_posting(entry: dict, raw: dict) -> Posting:
    """Build one Posting from retained evidence; used for collection and evidence replay."""
    site = parse_board(entry.get('board'))
    if entry.get('region', 'global') != 'global':
        raise ValueError("Workday region must be 'global'")
    company = _text(entry.get('company'), 'company', True)
    url, posting_id = validate_raw_route(raw, site)
    ld = raw['json_ld']
    if not isinstance(ld, dict) or not list(_candidates(ld)):
        raise ValueError('Workday evidence is not a schema.org JobPosting')
    title = _plain(ld.get('title'), 'title', True)
    description = _plain(ld.get('description'), 'description')
    locations, countries = _locations(ld.get('jobLocation'))
    dates = {}
    for key in ('datePosted', 'validThrough'):
        if ld.get(key) is not None:
            value = _text(ld[key], key)
            if value:
                dates[key] = value
    employment = ld.get('employmentType')
    employment_type = _meta(*(employment if isinstance(employment, list) else [employment]))
    return Posting(company, 'workday', entry['board'], posting_id, title,
                   ', '.join(dict.fromkeys(locations)), url, description, dates.get('datePosted', ''), '',
                   countries[0] if countries else '', tuple(dict.fromkeys(countries)), dates, raw,
                   '', '', employment_type)


def extra_fields(posting: Posting) -> dict:
    """Derived, inspectable Workday signals stored in posting_versions.extra_fields."""
    ld = posting.raw['json_ld']
    site = parse_board(posting.board)
    status, missing = evidence_completeness(ld)
    req = requisition_id(ld)
    org = ld.get('hiringOrganization')
    org_name = org.get('name') if isinstance(org, dict) and isinstance(org.get('name'), str) else None
    return {'workday': {
        'tenant': site.tenant,
        'career_site': site.site,
        'requisition_id': req,
        'cross_site_key': f'workday:{site.tenant}:{req}' if req else None,
        'evidence_format': 'schema.org/JobPosting',
        'evidence_completeness': status,
        'missing_fields': missing,
        'hiring_organization': html.unescape(org_name).strip() if org_name else None,
    }}


def pages_to_read(jobs: dict[str, str], leads=()) -> list[str]:
    """Posting ids to open: every job on a small site, else early-career addresses and reviewed leads."""
    if len(jobs) <= MAX_PAGES:
        return sorted(jobs)
    def title(url):
        return re.sub(r'[-_]+', ' ', unquote(urlsplit(url).path.rstrip('/').split('/')[-1].rsplit('_', 1)[0]))
    # Leads were chosen for their titles, so they come first when the bound applies.
    return sorted(leads)[:MAX_PAGES] + [p for p in sorted(jobs) if p not in leads and EARLY_CAREER.search(title(jobs[p]))][
        :max(0, MAX_PAGES - len(leads))]


def collect_workday(entry: dict, *, get_text, pause=time.sleep, stats: dict | None = None,
                    detail_pause: float = DETAIL_PAUSE_S) -> list[Posting]:
    """Enumerate one career site's sitemap and read each job page's JobPosting.

    The sitemap is mandatory: any failure there fails the collection, and nothing is published.
    On a large site only early-career pages are opened (see MAX_PAGES); the count left unread is recorded.
    Individual job pages are positive-only evidence. Pages that are gone, or carry no JobPosting,
    are skipped. Unavailable or malformed sitemap pages are tolerated up to a bound; failed dataset
    leads are only counted, so stale leads can neither fail nor loosen it. HTTP 429 always fails
    the collection.
    """
    site = parse_board(entry.get('board'))
    if entry.get('region', 'global') != 'global':
        raise ValueError("Workday region must be 'global'")
    _text(entry.get('company'), 'company', True)
    leads = dataset_leads(entry, site)
    try:
        sitemap = get_text(site.sitemap_url, accept='application/xml,text/xml;q=0.9', max_bytes=MAX_SITEMAP_BYTES)
    except HTTPStatusError as exc:
        if exc.challenge:
            raise FeedUnavailable('Workday site served a bot challenge; not circumvented, collection refused', exc) from None
        raise FeedUnavailable(f'Workday sitemap unavailable (HTTP {exc.status})', exc) from None
    jobs, non_job = parse_sitemap(sitemap, site)
    sitemap_count = len(jobs)
    supplemental = {pid: (url, rid) for pid, (url, rid) in leads.items() if pid not in jobs}
    jobs.update({pid: url for pid, (url, _) in supplemental.items()})
    if len(jobs) > MAX_JOBS:
        raise ValueError('Workday sitemap exceeds the bounded job count')
    postings: list[Posting] = []
    counts = Counter()
    missing_fields = Counter()
    wanted = pages_to_read(jobs, supplemental)
    tolerated = max(UNAVAILABLE_TOLERANCE_MIN, int(len(set(wanted) - set(supplemental)) * UNAVAILABLE_TOLERANCE_FRACTION))
    for index, posting_id in enumerate(wanted):
        url = jobs[posting_id]
        if index and detail_pause:
            pause(detail_pause)
        try:
            page = get_text(url, accept='text/html,application/xhtml+xml', max_bytes=MAX_PAGE_BYTES)
        except HTTPStatusError as exc:
            if exc.challenge:
                raise FeedUnavailable('Workday site served a bot challenge; not circumvented, collection refused', exc) from None
            if exc.status == 429:
                raise FeedUnavailable('Workday rate limited job-page retrieval (HTTP 429)', exc) from None
            counts['gone_since_enumeration' if exc.status in (404, 410) else
                   'lead_failed' if posting_id in supplemental else 'unavailable'] += 1
            if counts['unavailable'] > tolerated:
                # The result is already decided, so do not ask for the remaining pages.
                raise FeedUnavailable('too many unavailable Workday job pages; refusing partial publication', exc) from None
            continue
        except (ValueError, OSError):
            counts['lead_failed' if posting_id in supplemental else 'unavailable'] += 1
            continue
        try:
            job_posting = extract_job_posting(page)
        except ValueError:
            counts['lead_failed' if posting_id in supplemental else 'malformed'] += 1
            continue
        if job_posting is None:
            counts['no_job_posting'] += 1
            continue
        try:
            route = ({'registration_id': supplemental[posting_id][1]} if posting_id in supplemental
                     else {'sitemap_url': site.sitemap_url})
            posting = workday_posting(entry, {'job_url': url, **route, 'json_ld': job_posting})
        except ValueError:
            counts['lead_failed' if posting_id in supplemental else 'malformed'] += 1
            continue
        if posting.external_id != posting_id:
            raise ValueError('Workday posting identity changed during collection')
        status, missing = evidence_completeness(job_posting)
        counts[status] += 1
        missing_fields.update(missing)
        postings.append(posting)
        if posting_id in supplemental:
            counts['supplemental_positive'] += 1
    if counts['unavailable'] + counts['malformed'] > tolerated:
        raise ValueError('too many unavailable or malformed Workday job pages; refusing partial publication')
    if stats is not None:
        stats['source_records'] = len(postings) + counts['no_job_posting']
        stats['skipped_non_vacancies'] = counts['no_job_posting']
        stats['coverage'] = {
            'collection_contract': REQUEST_VERSION,
            'enumeration': {
                'method': 'robots_advertised_sitemap',
                'sitemap_url': site.sitemap_url,
                'job_urls': sitemap_count,
                'dataset_leads_offered': len(leads),
                'dataset_leads_outside_sitemap': len(supplemental),
                'dataset_leads_positive': counts['supplemental_positive'],
                'dataset_leads_failed': counts['lead_failed'],
                'non_job_urls': non_job,
                'known_cap': SITEMAP_KNOWN_CAP,
                'status': 'at_known_cap_possibly_truncated' if sitemap_count >= SITEMAP_KNOWN_CAP else 'below_known_cap_unverified',
                'independently_verified': False,
            },
            'job_pages': {
                'selected': len(wanted),
                'not_read': len(jobs) - len(wanted),
                'rule': 'all' if len(jobs) <= MAX_PAGES else 'early_career_address',
            },
            'vacancy_evidence': {
                'format': 'schema.org/JobPosting JSON-LD',
                'complete': counts['complete'],
                'partial': counts['partial'],
                'partial_missing_fields': dict(sorted(missing_fields.items())),
                'no_job_posting': counts['no_job_posting'],
                'gone_since_enumeration': counts['gone_since_enumeration'],
                'unavailable': counts['unavailable'],
                'malformed': counts['malformed'],
            },
            'absence': {'absence_safe': False, 'basis': 'sitemap_absence_is_not_closure'},
        }
    return postings
