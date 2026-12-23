"""Documented public Posting API, bounded positive-only offset pagination.

See https://developers.smartrecruiters.com/docs/endpoints. Never follow a
response's ref or applyUrl as an HTTP request; derive detail URLs locally.
"""
from html import escape
import re
import time
from urllib.parse import urlsplit

from .feeds import BOARD, Posting, _text, _object, _list, _meta, public_url

REQUEST_VERSION = 'smartrecruiters:public-postings-detail-v1'
PAGE_SIZE = 50
MAX_JOBS = 500
PAUSE = 0.5
SECTIONS = ('companyDescription', 'jobDescription', 'qualifications', 'additionalInformation')


def base_url(entry):
    board = entry.get('board')
    if not isinstance(board, str) or not BOARD.fullmatch(board) or entry.get('region', 'global') != 'global':
        raise ValueError('invalid SmartRecruiters board scope')
    return f'https://api.smartrecruiters.com/v1/companies/{board}/postings'


def native_id(record, board):
    record = _object(record, 'SmartRecruiters posting')
    pid = record.get('id')
    if not isinstance(pid, str) or not re.fullmatch(r'[0-9]{1,32}', pid):
        raise ValueError('invalid SmartRecruiters posting ID')
    company = _object(record.get('company'), 'SmartRecruiters company')
    if not isinstance(company.get('identifier'), str) or company['identifier'].lower() != board.lower():
        raise ValueError('SmartRecruiters posting belongs to another company')
    return pid


def validate_raw(entry, raw):
    base_url(entry)
    if not isinstance(raw, dict) or set(raw) != {'summary', 'detail'}:
        raise ValueError('expected retained SmartRecruiters summary and detail')
    pid = native_id(raw['summary'], entry['board'])
    detail = raw['detail']
    if native_id(detail, entry['board']) != pid:
        raise ValueError('SmartRecruiters detail posting ID mismatch')
    if 'active' in detail and detail['active'] is not True:
        raise ValueError('SmartRecruiters detail is not active')
    url = detail.get('applyUrl')
    if not public_url(url):
        raise ValueError('invalid SmartRecruiters application URL')
    u = urlsplit(url)
    parts = u.path.strip('/').split('/')
    if (u.hostname not in ('jobs.smartrecruiters.com', 'www.smartrecruiters.com')
            or len(parts) != 2 or parts[0].lower() != entry['board'].lower()
            or not re.fullmatch(re.escape(pid) + r'(?:-[^/]+)?', parts[1])):
        raise ValueError('SmartRecruiters application URL scope mismatch')
    return pid


def smartrecruiters_posting(entry, raw):
    pid = validate_raw(entry, raw)
    d = raw['detail']
    summary = raw['summary']
    title = _text(d.get('name'), 'name', True)
    location = _object(d.get('location'), 'location')
    country = _text(location.get('country'), 'country')
    loc = ', '.join(dict.fromkeys(_text(location.get(k), k) for k in ('city', 'region', 'country') if location.get(k)))
    sections = _object(_object(d.get('jobAd'), 'jobAd').get('sections'), 'sections')
    parts = []
    for section in SECTIONS:
        if section not in sections:
            continue
        item = _object(sections[section], section)
        heading = _text(item.get('title'), 'section title')
        body = _text(item.get('text'), 'section text')
        if heading:
            parts.append(f'<h2>{escape(heading)}</h2>')
        if body:
            parts.append(body)
    if not _text(_object(sections.get('jobDescription'), 'jobDescription').get('text'), 'jobDescription.text', True):
        raise ValueError('missing SmartRecruiters job description')
    dates = {}
    released = _text(d.get('releasedDate', summary.get('releasedDate')), 'releasedDate')
    if released:
        dates['releasedDate'] = released
    def label(k):
        obj = d.get(k, summary.get(k))
        return _meta(obj.get('label')) if isinstance(obj, dict) else ''
    return Posting(_text(entry['company'], 'company', True), 'smartrecruiters', entry['board'], pid,
                   title, loc, d['applyUrl'], '\n'.join(parts), released, '', country,
                   (country,) if country else (), dates, raw, label('department'), '', label('typeOfEmployment'))


def collect_smartrecruiters(entry, *, get_json, pause=time.sleep, stats=None):
    base = base_url(entry)
    _text(entry.get('company'), 'company', True)
    rows = {}
    expected_total = None
    offset = 0
    while True:
        if offset:
            pause(PAUSE)
        page = _object(get_json(f'{base}?limit={PAGE_SIZE}&offset={offset}'), 'posting list')
        total = page.get('totalFound')
        if (type(total) is not int or not 0 <= total <= MAX_JOBS
                or type(page.get('offset')) is not int or page['offset'] != offset
                or type(page.get('limit')) is not int or not 1 <= page['limit'] <= PAGE_SIZE):
            raise ValueError('invalid or over-budget SmartRecruiters enumeration')
        if expected_total is not None and total != expected_total:
            raise ValueError('SmartRecruiters total changed during pagination')
        expected_total = total
        content = _list(page.get('content'), 'content')
        if len(content) != min(page['limit'], total - offset):
            raise ValueError('incomplete SmartRecruiters page')
        for item in content:
            pid = native_id(item, entry['board'])
            if pid in rows:
                raise ValueError('duplicate SmartRecruiters posting across pages')
            rows[pid] = item
        offset += len(content)
        if offset == total:
            break
    postings = []
    for pid, summary in sorted(rows.items()):
        pause(PAUSE)
        detail = get_json(f'{base}/{pid}')
        # Full parsed source objects remain independently identifiable in retained evidence.
        postings.append(smartrecruiters_posting(entry, {'summary': summary, 'detail': detail}))
    if stats is not None:
        stats.update(source_records=len(postings), skipped_non_vacancies=0, coverage={
            'collection_contract': REQUEST_VERSION,
            'enumeration': {'method': 'public_offset_pagination', 'reported_total': expected_total,
                            'unique_ids': len(rows), 'independently_verified': False},
            'absence': {'absence_safe': False, 'basis': 'offset_pagination_not_a_consistent_snapshot'},
        })
    return postings
