"""Formal mapping from document-local condition readings to Ossie ConditionClaim values.

The table is data and an explicit input to the computation. Changing it re-runs this step only, and
earlier claims keep the table they were made with. A pair missing from the table is never guessed:
it stays in the envelope as an unresolved mention.
"""
from .common import AnalysisError
from .condition_cas import load

APPLICANT = ('work_authorisation', 'citizenship', 'clearance')
MAPPING = {
    'revision': 'condition-map-1',
    'rules': [
        *({'target': 'sponsorship', 'reading': r, 'set': {'kind': 'sponsorship', 'availability': v}} for r, v in (
            ('offer', 'offered'), ('listed', 'offered'), ('hedged', 'conditional'), ('refusal', 'unavailable'), ('must_not_need', 'unavailable'))),
        *({'target': k, 'reading': r, 'set': {'kind': k, 'modality': v}} for k in APPLICANT for r, v in (
            ('requirement', 'required'), ('listed', 'required'), ('preference', 'preferred'))),
        # The advert itself leaves these open ("some projects may need SC"). The qualifier says how.
        *({'target': k, 'reading': 'contingent', 'set': {'kind': k, 'modality': 'unresolved'}} for k in ('citizenship', 'clearance')),
        *({'target': k, 'reading': 'acceptance', 'set': {'kind': k, 'modality': 'accepted'}} for k in ('work_authorisation', 'citizenship')),
    ],
}


def _span(projection, annotation, role):
    ordinal = annotation.block.ordinal
    if not 0 <= ordinal < len(projection['blocks']):
        raise AnalysisError('invalid_block_reference')
    b = projection['blocks'][ordinal]
    if (annotation.block.begin, annotation.block.end, annotation.block.fieldPath) != (b['begin'], b['end'], b['field_path']):
        raise AnalysisError('invalid_block_reference')
    if not b['begin'] <= annotation.begin < annotation.end <= b['end']:
        raise AnalysisError('invalid_span')
    return {'role': role, 'start_offset': annotation.begin, 'end_offset': annotation.end, 'offset_unit': 'unicode_codepoint',
            'exact_quote': projection['text'][annotation.begin:annotation.end], 'field_path': b['field_path'],
            'block_ordinal': ordinal, 'html_path': b['html_path']}


def _absorb(claims):
    """"We do sponsor visas. However, we cannot for every role." is one conditional statement, not an offer and a condition."""
    kept = []
    for c in claims:
        limit = next((o for o in claims if c['detail'].get('availability') == 'offered' and o['detail'].get('availability') == 'conditional'
                      and o['evidence'][0]['block_ordinal'] == c['evidence'][0]['block_ordinal']), None)
        if limit is None:
            kept.append(c)
        else:
            limit['evidence'].append({**c['evidence'][0], 'role': 'context'})
    return kept


def mapped(projection, condition_document, contract, mapping):
    result = {'candidates': [], 'unresolved': [], 'status': projection['status'], 'mapping_revision': mapping['revision']}
    cas = load(condition_document, projection)
    if cas is None:
        return result
    table = {(r['target'], r['reading']): r['set'] for r in mapping['rules']}
    if len(table) != len(mapping['rules']):
        raise AnalysisError('ambiguous_condition_mapping')
    merged = {}
    for s in sorted(cas.select('gjw.ConditionStatement'), key=lambda x: (x.begin, x.target.begin, x.target.end)):
        parts = {'target': s.target, 'cue': s.cue, 'qualifier': s.qualifier, 'scope': s.scope, 'prompt': s.prompt}
        evidence = [_span(projection, s, 'statement')] + [_span(projection, a, role) for role, a in parts.items() if a is not None]
        for i in projection['blocks'][s.block.ordinal]['headings']:
            h = projection['blocks'][i]
            evidence.append({'role': 'heading', 'start_offset': h['begin'], 'end_offset': h['end'], 'offset_unit': 'unicode_codepoint',
                             'exact_quote': projection['text'][h['begin']:h['end']], 'field_path': h['field_path'], 'block_ordinal': i,
                             'html_path': h['html_path']})
        values = table.get((s.target.value, s.reading))
        if values is None:
            result['unresolved'].append({'kind': s.target.value, 'reason': 'unmapped_reading:' + s.reading, 'evidence': evidence})
            continue
        detail = {**values, 'wording': s.get_covered_text()}
        if s.qualifier is not None:
            detail['condition_text'] = s.qualifier.get_covered_text()
        if not set(detail) <= set(contract['fields']) or any(detail[f] not in contract['choices'][f] for f in ('kind', 'modality', 'availability') if f in detail) \
                or ('modality' in detail) == ('availability' in detail):
            raise AnalysisError('mapping_contract_violation')
        # One sentence can name the same thing twice ("no sponsorship, and we cannot support visas"). That is one claim.
        key = (s.begin, s.end, *sorted(values.items()))
        if key in merged:
            known = {(e['role'], e['start_offset'], e['end_offset']) for e in merged[key]['evidence']}
            merged[key]['evidence'] += [e for e in evidence if (e['role'], e['start_offset'], e['end_offset']) not in known]
            continue
        merged[key] = {'type': contract['detail'], 'detail': detail, 'reading': s.reading,
                       'scope_text': s.scope.get_covered_text() if s.scope is not None else None, 'evidence': evidence, 'review_reasons': []}
    result['candidates'] = _absorb(list(merged.values()))
    # Opposite answers inside one sentence mean the rules misread it. Opposite answers in different sentences are
    # the employer's own wording: both are published and retrieval reports the conflict.
    for c in result['candidates']:
        same = [o for o in result['candidates'] if o is not c and o['detail']['kind'] == c['detail']['kind']
                and o['evidence'][0]['start_offset'] == c['evidence'][0]['start_offset']]
        if same:
            c['review_reasons'].append('competing_readings_in_sentence')
    return result
