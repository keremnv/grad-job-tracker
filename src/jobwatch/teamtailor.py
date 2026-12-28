"""Candidate reader for Teamtailor's documented public job feed (`/jobs.rss`). NOT ROUTED: `feeds.collect_board` and `PROVIDERS` do not know it.

The bounded December 2026 experiment checked seven hosts and the next first page.
See docs/ontology/releases/v0.1/TEAMTAILOR.md for the scope and remaining activation gates.

A board is one exact careers host, because two thirds of the tenants seen use the employer's own domain. The job number in the advert's
address is the identity. Positive only: a job that is missing from the feed is never evidence that it closed.
"""
from datetime import timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
import re
import time
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

from .feeds import BOARD, Posting, _text, public_url

REQUEST_VERSION = 'teamtailor:jobs-rss-v0-unverified'
PAGE_SIZE = 100
MAX_JOBS = 500
MAX_DEPTH = 6
MAX_PAGE_BYTES = 4_000_000
MAX_FEED_BYTES = 40_000_000
PAUSE = 1.0
TT = '{https://teamtailor.com/locations}'
HOST = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}')
JOB_PATH = re.compile(r'/jobs/([0-9]{1,20})(?:-[^/]+)?')


def board_host(entry):
    host = entry.get('board')
    if (not isinstance(host, str) or not HOST.fullmatch(host) or not BOARD.fullmatch(host)
            or host in ('teamtailor.com', 'www.teamtailor.com') or entry.get('region', 'global') != 'global'):
        raise ValueError('Teamtailor board must be one exact careers host')
    return host


def page_url(entry, offset):
    return f'https://{board_host(entry)}/jobs.rss?per_page={PAGE_SIZE}&offset={offset}'


def native_id(url, host):
    """The job number of an advert on exactly this host."""
    if not public_url(url):
        raise ValueError('invalid Teamtailor advert address')
    u = urlsplit(url)
    match = JOB_PATH.fullmatch(u.path)
    if u.hostname != host:
        raise ValueError('Teamtailor advert is on another host')
    if not match or u.query or u.fragment or re.search(r'[/\\\x00-\x1f\x7f]', unquote(u.path.rsplit('/', 1)[1])):
        raise ValueError('unrecognised Teamtailor advert address')
    return match[1]


def _tree(element, depth=0):
    """Every element and attribute as received, so nothing unknown is lost. Names keep their XML namespace."""
    if depth > MAX_DEPTH:
        raise ValueError('Teamtailor feed is nested too deeply')
    node = {'tag': element.tag, 'text': element.text or ''}
    if element.attrib:
        node['attributes'] = dict(element.attrib)
    if element.tail:
        node['tail'] = element.tail
    if len(element):
        node['children'] = [_tree(child, depth + 1) for child in element]
    return node


def _all(node, tag):
    return [c for c in node.get('children', ()) if c['tag'] == tag]


def _one(node, tag, required=False):
    """Text of the only element with this name. A repeated element is ambiguous, never first-wins."""
    found = _all(node, tag)
    if len(found) > 1 or (found and found[0].get('children')):
        raise ValueError(f'ambiguous Teamtailor {tag}')
    return _text(found[0]['text'].strip() if found else None, tag, required)


def parse_feed(text):
    """The items of one feed page. Anything but a plain RSS 2.0 document with one channel is an error, not an empty board."""
    if not isinstance(text, str) or re.search(r'<!(?:DOCTYPE|ENTITY)', text, re.I):
        raise ValueError('Teamtailor feed must be plain XML without a DTD')
    if len(text.encode()) > MAX_PAGE_BYTES:
        raise ValueError('oversized Teamtailor page')
    try:
        root = ElementTree.fromstring(text.lstrip('\ufeff'))
    except ElementTree.ParseError:
        raise ValueError('malformed Teamtailor feed') from None
    channels = root.findall('channel')
    if root.tag != 'rss' or root.get('version') != '2.0' or len(channels) != 1:
        raise ValueError('unexpected Teamtailor feed shape')
    items = channels[0].findall('item')
    if len(items) > PAGE_SIZE:
        raise ValueError('Teamtailor page holds more jobs than requested')
    if len(list(root.iter('item'))) != len(items):
        raise ValueError('unexpected Teamtailor item location')
    return [_tree(item) for item in items]


def _places(item):
    """One 'City, Country' for each place, and the countries as written. The office name stands in when there is no city."""
    places, countries = [], []
    for group in _all(item, TT + 'locations'):
        for place in _all(group, TT + 'location'):
            name, city, country = (_one(place, TT + tag) for tag in ('name', 'city', 'country'))
            places.append(', '.join(x for x in (city or name, country) if x))
            countries.append(country)
    return tuple(dict.fromkeys(x for x in places if x)), tuple(dict.fromkeys(x for x in countries if x))


def teamtailor_posting(entry, raw):
    """Rebuild one posting from its retained feed item, so stored evidence can be read again."""
    host = board_host(entry)
    if not isinstance(raw, dict) or set(raw) != {'feed_item'} or not isinstance(raw['feed_item'], dict):
        raise ValueError('expected one retained Teamtailor feed item')
    item = raw['feed_item']
    url = _one(item, 'link', True)
    pid = native_id(url, host)
    published, dates = _one(item, 'pubDate'), {}
    if published:
        dates['pubDate'] = published
        try:
            when = parsedate_to_datetime(published)
        except ValueError:
            raise ValueError('invalid Teamtailor pubDate') from None
        published = when.astimezone(timezone.utc).isoformat() if when.tzinfo else ''  # without a zone the moment is unknown
    places, countries = _places(item)
    return Posting(_text(entry.get('company'), 'company', True), 'teamtailor', host, pid, _one(item, 'title', True), '; '.join(places), url,
                   _one(item, 'description', True), published, '', countries[0] if countries else '', countries, dates, raw,
                   _one(item, TT + 'department'), _one(item, TT + 'role'))


def collect_teamtailor(entry, *, get_text, pause=time.sleep, stats=None):
    """Read pages until one brings no new job. The extra request replaces trust in an undocumented page size or a short page."""
    board_host(entry)
    postings, guids, pages, offset = {}, {}, [], 0
    total_bytes = 0
    while True:
        if offset:
            pause(PAUSE)
        text = get_text(page_url(entry, offset))
        items = parse_feed(text)
        total_bytes += len(text.encode())
        if total_bytes > MAX_FEED_BYTES:
            raise ValueError('over-budget Teamtailor feed bytes')
        new = 0
        for item in items:
            posting = teamtailor_posting(entry, {'feed_item': item})
            pid, guid = posting.external_id, _one(item, 'guid')
            if guid and guids.setdefault(guid, pid) != pid:
                raise ValueError('one Teamtailor guid names two jobs')
            if pid not in postings:
                postings[pid] = posting
                new += 1
            elif postings[pid] != posting:
                raise ValueError('one Teamtailor job number has two versions in one reading')
        pages.append({'offset': offset, 'sha256': sha256(text.encode()).hexdigest(), 'items': len(items), 'new': new})
        if len(postings) > MAX_JOBS:
            raise ValueError('over-budget Teamtailor enumeration')
        if not new:
            break
        offset += len(items)
    if stats is not None:
        stats.update(source_records=len(postings), skipped_non_vacancies=0, coverage={
            'collection_contract': REQUEST_VERSION,
            'enumeration': {'method': 'public_offset_pagination', 'pages': pages, 'unique_ids': len(postings), 'independently_verified': False,
                            # A full page repeated at another offset means the offset was ignored, so later jobs may exist unseen.
                            'ended': 'repeated_page' if items else 'empty_page'},
            'absence': {'absence_safe': False, 'basis': 'offset_pagination_not_a_consistent_snapshot'},
        })
    return [postings[pid] for pid in sorted(postings, key=int)]


def pilot_snapshot(entry, *, get_text, previous, pause=time.sleep):
    """Offline pilot contract. The caller must enforce approved host, robots and byte budgets.

    Previous is the last accepted job number to GUID map for this exact board.
    Require one page of at most 100 jobs and an empty terminal page. Reject drift
    before returning any postings or updating the caller's baseline.
    """
    if not previous or any(not guid for guid in previous.values()):
        raise ValueError('Teamtailor pilot requires a verified identifier baseline')
    by_guid = {guid: number for number, guid in previous.items()}
    if len(by_guid) != len(previous):
        raise ValueError('Teamtailor pilot baseline has duplicate GUIDs')
    requests = 0

    def bounded(url):
        nonlocal requests
        if requests >= 2:
            raise ValueError('Teamtailor pilot page budget exceeded')
        requests += 1
        return get_text(url)

    stats = {}
    jobs = collect_teamtailor(entry, get_text=bounded, pause=pause, stats=stats)
    if stats['coverage']['enumeration']['ended'] != 'empty_page':
        raise ValueError('Teamtailor pilot requires a terminal empty page')
    identifiers = {}
    for job in jobs:
        number = job.external_id
        guid = _one(job.raw['feed_item'], 'guid', True)
        if previous.get(number, guid) != guid or by_guid.get(guid, number) != number:
            raise ValueError('Teamtailor pilot identifier changed')
        identifiers[number] = guid
    if not identifiers.keys() & previous.keys():
        raise ValueError('Teamtailor pilot lacks overlapping identifiers')
    return jobs, identifiers
