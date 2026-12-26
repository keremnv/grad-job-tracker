"""Exact field selection for retained records, never a reconstructed provider response."""
import json
import re
from .common import AnalysisError, bytes_digest, digest
from jobwatch.feeds import _identity, _link
from jobwatch.workday import validate_raw_route, parse_board

PROVIDERS = {'greenhouse', 'ashby', 'lever', 'workable', 'workday', 'smartrecruiters'}
ORIGINS = {'collector', 'git_history', 'legacy_index'}


def at(record, pointer):
    """Resolve an actual JSON pointer (our generated paths contain no escapes)."""
    value = record
    for segment in pointer.split('/')[1:]:
        if isinstance(value, dict):
            value = value.get(segment)
        elif isinstance(value, list) and segment.isascii() and segment.isdigit() and int(segment) < len(value):
            value = value[int(segment)]
        else:
            return None
    return value


def validate_identity(record, *, provider, origin, board, native_id, region='global'):
    if provider not in PROVIDERS or origin not in ORIGINS or not isinstance(record, dict):
        raise AnalysisError('unsupported_retained_source')
    try:
        if origin == 'legacy_index':
            row = record['legacy_row']
            if (row['provider'], row['board'].lower(), str(row['external_id'])) != (
                    provider, board.lower(), native_id):
                raise ValueError
            return
        if provider == 'workday':
            site = parse_board(board)
            if not isinstance(record['json_ld'], dict):
                raise ValueError
            _, supplied = validate_raw_route(record, site)
        elif provider == 'smartrecruiters':
            from jobwatch.smartrecruiters import validate_raw
            supplied = validate_raw({'board': board, 'region': region}, record)
        elif provider == 'ashby':
            if origin == 'git_history' and record.get('id') is not None:
                # The frozen importer validated these old native IDs directly.
                supplied = _identity(record['id'])
            else:
                _, supplied = _link(record.get('jobUrl') or record.get('applyUrl'), provider, board, region)
                if record.get('id') is not None and _identity(record['id']) != supplied:
                    raise ValueError
        else:
            supplied = _identity(record['shortcode' if provider == 'workable' else 'id'])
        if supplied != native_id:
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise AnalysisError('retained_member_identity_mismatch') from exc


def fields(record, provider, origin):
    """Return ordered, independent source fields with explicit representation type.

    No concatenation masquerades as a native source field. For legacy snapshots
    use only the description belonging to that exact indexed row.
    """
    if origin == 'legacy_index':
        row = record['legacy_row']
        if isinstance(row.get('description'), str):
            if row.get('description_sha256') is not None and bytes_digest(row['description'].encode('utf-8')) != row['description_sha256']:
                raise AnalysisError('legacy_description_digest_mismatch')
            return [('/legacy_row/description', 'plain')]
        sha = row.get('description_sha256')
        if sha is None:
            return []
        if not isinstance(sha, str) or not re.fullmatch('[0-9a-f]{64}', sha):
            raise AnalysisError('invalid_legacy_description_reference')
        path = '/descriptions/' + sha
        item = at(record, path)
        if not isinstance(item, dict) or item.get('available') is not True:
            return []
        body = item.get('text')
        if not isinstance(body, str) or bytes_digest(body.encode('utf-8')) != sha:
            raise AnalysisError('legacy_description_digest_mismatch')
        return [(path + '/text', 'plain')]
    if provider == 'greenhouse':
        return [('/content', 'html')]
    if provider == 'workable':
        return [('/description', 'html')]
    if provider == 'workday':
        return [('/json_ld/description', 'html')]
    if provider == 'smartrecruiters':
        from jobwatch.smartrecruiters import SECTIONS
        sections = at(record, '/detail/jobAd/sections')
        if not isinstance(sections, dict):
            raise AnalysisError('invalid_smartrecruiters_sections')
        return [(f'/detail/jobAd/sections/{key}/{field}', kind)
                for key in SECTIONS if key in sections
                for field, kind in (('title', 'heading'), ('text', 'html'))]
    if provider == 'ashby':
        return [('/descriptionHtml', 'html')] if record.get('descriptionHtml') else [('/descriptionPlain', 'plain')]
    if provider == 'lever':
        selected = [('/descriptionPlain', 'plain')] if record.get('descriptionPlain') else [('/description', 'html')]
        lists = record.get('lists', [])
        if not isinstance(lists, list) or any(not isinstance(x, dict) for x in lists):
            raise AnalysisError('invalid_retained_lever_lists')
        for i in range(len(lists)):
            selected += [(f'/lists/{i}/text', 'heading'), (f'/lists/{i}/content', 'html')]
        selected += [('/additionalPlain', 'plain')] if record.get('additionalPlain') else [('/additional', 'html')]
        return selected
    raise AnalysisError('unsupported_retained_source')


def source_from_row(row):
    raw = bytes(row['evidence'])
    if bytes_digest(raw) != row['evidence_sha256']:
        raise AnalysisError('retained_document_digest_mismatch')
    try:
        record = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise AnalysisError('invalid_retained_json') from exc
    validate_identity(record, provider=row['provider'], origin=row['origin'],
                      board=row['board'], native_id=row['native_id'], region=row.get('region', 'global'))
    # Verify field contract before any document/execution exists.
    selection = fields(record, row['provider'], row['origin'])
    return {'listing_version': str(row['id']),
            'retained_document': digest(['retained-posting-version', str(row['id'])]),
            'evidence_origin': row['origin'], 'provider': row['provider'],
            'evidence_digest': row['evidence_sha256'], 'source_fields': selection,
            'record': record}
