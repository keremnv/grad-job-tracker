"""Reference labels from source evidence. Never reads a matcher, blocker or model output.

A label needs at least two agreeing pieces of evidence, one of which is a provider-native field
that is withheld from every arm (`hidden`), unless the rule is an explicit contradiction stated
in the adverts themselves (`stated`). Shared identifiers alone never give `same`; different
identifiers alone never give `different`. Everything else stays `unresolved`.
"""
import re
from jobwatch.resolution.matching import norm

YEAR = re.compile(r'\b(20[2-3]\d)\b')
LEVELS = {'intern': r'intern|internship|placement|summer analyst|year in industry',
          'graduate': r'graduate|new grad|entry level', 'phd': r'phd', 'apprentice': r'apprentice|apprenticeship',
          'junior': r'junior|associate', 'senior': r'senior|sr', 'staff': r'staff', 'lead': r'lead|leader',
          'principal': r'principal', 'manager': r'manager', 'director': r'director|head|vp|vice president'}
LEVELS = {k: re.compile(r'\b(?:' + v + r')\b') for k, v in LEVELS.items()}
STOP = set('a an and at for in of on or the to with start intake cohort programme program scheme role uk'.split())


def years(title):
    return frozenset(YEAR.findall(title))


def levels(title):
    t = norm(title)
    return frozenset(k for k, p in LEVELS.items() if p.search(t))


def role_words(title):
    return frozenset(w for w in norm(title).split() if w not in STOP and not YEAR.fullmatch(w))


def places(location):
    return frozenset(filter(None, (norm(x) for x in re.split(r',|;|\bor\b|/', location))))


def native(provider, evidence):
    """Provider-native facts that no arm receives. `created` is the provider's own posting-creation time."""
    if 'legacy_row' in evidence:
        evidence = evidence['legacy_row'].get('raw') or {}
    e = evidence
    f = {'requisition': None, 'job': None, 'created': None, 'unit': None, 'contract': None}
    if provider == 'greenhouse':
        f.update(requisition=e.get('requisition_id'), job=e.get('internal_job_id'), created=e.get('first_published'),
                 unit='/'.join(sorted(d['name'] for d in e.get('departments') or [] if d.get('name'))) or None)
    elif provider == 'lever':
        c = e.get('categories') or {}
        f.update(created=e.get('createdAt'), unit=c.get('team'), contract=c.get('commitment'))
    elif provider == 'ashby':
        f.update(created=e.get('publishedAt'), unit=e.get('team'), contract=e.get('employmentType'))
    elif provider == 'workday':
        ld = e.get('json_ld') or {}
        ident = ld.get('identifier')
        kind = ld.get('employmentType')
        f.update(requisition=ident.get('value') if isinstance(ident, dict) else None, created=ld.get('datePosted'),
                 contract=' '.join(kind) if isinstance(kind, list) else kind)
    elif provider == 'workable':
        f.update(requisition=e.get('code') or None, created=e.get('published_on') or e.get('created_at'),
                 unit=e.get('department') or None, contract=e.get('employment_type') or None)
    return {k: str(v).strip() if v not in (None, '') else None for k, v in f.items()}


def label(a, b):
    """a, b: dataset rows (key, provider, board, employer, title, location, native, runs, first_seen, missing_since)."""
    n, m = a['native'], b['native']
    ya, yb = years(a['title']), years(b['title'])
    la, lb = levels(a['title']), levels(b['title'])
    wa, wb = role_words(a['title']), role_words(b['title'])
    eq = lambda k: bool(n[k] and n[k] == m[k])
    ne = lambda k: bool(n[k] and m[k] and n[k] != m[k])
    same_title, intake_conflict = norm(a['title']) == norm(b['title']), bool(ya and yb and not ya & yb)

    def out(verdict, rule, basis, *evidence):
        return {'label': verdict, 'rule': rule, 'basis': basis, 'evidence': list(evidence)}

    if a['employer'] != b['employer']:
        if norm(a['company']) != norm(b['company']) and not a['agency'] and not b['agency']:
            return out('different', 'distinct_named_employers', 'stated', 'company', 'board')
        return out('unresolved', 'employer_alias_or_agency', None, 'company')
    if intake_conflict:
        # Applies to one listing key too: an advert rewritten for the next intake is a new opportunity.
        return out('different', 'explicit_intake_conflict', 'stated+hidden' if ne('requisition') or ne('created') else 'stated',
                   'title.start_year', *(k for k in ('requisition', 'created') if ne(k)))
    if a['key'] == b['key']:
        if not eq('created') or ne('requisition') or ne('job'):
            return out('unresolved', 'same_key_without_unchanged_creation_record', None)
        pa, pb = places(a['location']), places(b['location'])
        if pa and pb and not pa & pb:
            return out('unresolved', 'same_key_relocated', None)      # Consistent with the open location-variant question.
        if same_title:
            return out('same', 'continuous_native_record', 'hidden', 'native.created', 'title',
                       *(k for k in ('requisition', 'job') if eq(k)))
        if la == lb and ya == yb and (wa <= wb or wb <= wa) and (eq('requisition') or eq('job')):
            return out('same', 'retitled_native_record', 'hidden', 'native.created', 'requisition_or_job', 'title.containment')
        return out('unresolved', 'same_key_role_wording_changed', None)
    if eq('requisition') and (eq('job') or a['board'] != b['board'] and a['provider'] == b['provider'] == 'workday'):
        if same_title and ya == yb and places(a['location']) == places(b['location']):
            return out('same', 'same_requisition_role_and_place', 'hidden', 'native.requisition', 'title', 'location')
        return out('unresolved', 'shared_requisition_different_wording', None)
    if same_title and ya == yb:
        if places(a['location']) != places(b['location']):
            # The ontology says several openings can belong to one opportunity. Do not settle that by rule.
            return out('unresolved', 'location_variant_definition_gap', None)
        return out('unresolved', 'same_advert_separate_record', None)
    if set(a['runs']) & set(b['runs']) or (a['first_seen'] <= b['last_seen'] and b['first_seen'] <= a['last_seen']):
        if la and lb and not la & lb and (ne('requisition') or ne('unit') or ne('contract')):
            return out('different', 'colisted_distinct_level', 'stated+hidden', 'title.level', 'co-listing',
                       *(k for k in ('requisition', 'unit', 'contract') if ne(k)))
        if not wa & wb and ne('unit'):
            return out('different', 'colisted_disjoint_role_and_unit', 'stated+hidden', 'title', 'native.unit', 'co-listing')
    return out('unresolved', 'insufficient_independent_evidence', None)
