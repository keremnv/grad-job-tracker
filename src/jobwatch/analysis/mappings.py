"""Narrow C3 binding-to-claim mappings, with unresolved and review envelopes."""
from datetime import date
import re

from .cas_analysis import load
from .common import AnalysisError

SAFE_HEADINGS={'required','preferred','qualifications','requirements','essential requirements',
               'desirable requirements','application details','application dates','key dates',
               'dates','graduate intake','graduate programme','graduate scheme'}
LABELS={'required':'required','preferred':'preferred','start date':'employment_start',
        'application deadline':'closes'}


def span(cas, projection, annotation, role):
    block=annotation.block
    if block is None:
        raise AnalysisError('missing_source_block')
    ordinal=block.ordinal
    if not 0<=ordinal<len(projection['blocks']):
        raise AnalysisError('invalid_block_reference')
    b=projection['blocks'][ordinal]
    if (block.begin,block.end,block.fieldPath)!=(b['begin'],b['end'],b['field_path']):
        raise AnalysisError('invalid_block_reference')
    if not block.begin<=annotation.begin<annotation.end<=block.end:
        raise AnalysisError('invalid_span')
    return {'role':role,'start_offset':annotation.begin,'end_offset':annotation.end,
            'offset_unit':'unicode_codepoint','exact_quote':cas.sofa_string[annotation.begin:annotation.end],
            'field_path':b['field_path'],'block_ordinal':ordinal,'html_path':b['html_path']}


def heading_evidence(cas,projection,annotation):
    b=projection['blocks'][annotation.block.ordinal]
    result=[]
    for i in b['headings']:
        h=projection['blocks'][i]
        result.append({'role':'heading','start_offset':h['begin'],'end_offset':h['end'],
                       'offset_unit':'unicode_codepoint','exact_quote':cas.sofa_string[h['begin']:h['end']],
                       'field_path':h['field_path'],'block_ordinal':i,'html_path':h['html_path']})
    return result


def normal_date(raw):
    raw=re.sub(r'(?<=\d)(st|nd|rd|th)\b','',raw,flags=re.I)
    parts=raw.lower().split()
    months={m:i for i,m in enumerate('january february march april may june july august september october november december'.split(),1)}
    if len(parts)==3:
        d=date(int(parts[2]),months[parts[1]],int(parts[0])).isoformat()
        return {'precision_label':'day','normalised_value':d,'earliest':d,'latest':d}
    if len(parts)==2:
        month=f"{int(parts[1]):04d}-{months[parts[0]]:02d}"
        return {'precision_label':'month','normalised_value':month}
    raise ValueError('invalid date')


def mapped(projection,annotated_document,family,contract,grade_codes=None):
    cas=load(annotated_document,projection)
    target_kind='grade' if family=='qualification' else 'date'
    cue_kind='modality' if family=='qualification' else 'event'
    candidates,unresolved,bound=[],[],set()
    mentions=list(cas.select('gjw.Mention'))
    for binding in cas.select('gjw.Binding'):
        cue,target=binding.cue,binding.target
        if target is None or cue is None:
            raise AnalysisError('incomplete_binding')
        if target.kind!=target_kind:
            continue
        if (not any(x is cue for x in mentions) or not any(x is target for x in mentions)
                or cue.block is not target.block or not
                0<=binding.begin==cue.begin<cue.end<=target.begin<target.end==binding.end<=len(cas.sofa_string)):
            raise AnalysisError('invalid_binding')
        if cue.kind!=cue_kind or cue.get_covered_text().lower()!=cue.value or cue.value not in LABELS:
            continue
        # Require a complete labelled line within the same structural block;
        # do not bind across lines, quoted phrases, or compound alternatives.
        block=target.block
        body=block.get_covered_text()
        relative=cue.begin-block.begin
        line=body[body.rfind('\n',0,relative)+1:].split('\n',1)[0].strip()
        if line!=binding.get_covered_text():
            continue
        separator=cas.sofa_string[cue.end:target.begin]
        if not re.fullmatch(r'[ \t]*:[ \t]*(?:Midnight,[ \t]*)?' if family=='timing' else r'[ \t]*:[ \t]*',separator,re.I):
            continue
        detail={'wording':line}
        try:
            if family=='qualification':
                code=grade_codes.get(target.get_covered_text())
                if not isinstance(code,str) or not code.strip():
                    continue
                detail.update(modality=LABELS[cue.value],classification_code=code)
            else:
                detail.update(kind=LABELS[cue.value],**normal_date(target.get_covered_text()))
        except (ValueError,KeyError):
            continue
        if detail[contract['field']] not in contract['choices'] or not set(detail)<=set(contract['fields']):
            raise AnalysisError('mapping_contract_violation')
        ev=[span(cas,projection,cue,'cue'),span(cas,projection,target,'target')]
        ev.append({**ev[0],'role':'binding','end_offset':target.end,'exact_quote':binding.get_covered_text()})
        headings=heading_evidence(cas,projection,target)
        ev.extend(headings)
        reasons=[]
        if any(x['exact_quote'].strip().lower() not in SAFE_HEADINGS for x in headings):
            reasons.append('unverified_heading_scope')
        if family=='qualification' and any(x['exact_quote'].strip().lower() in {'required','preferred'}
                    and x['exact_quote'].strip().lower()!=detail['modality'] for x in headings):
            reasons.append('heading_modality_disagreement')
        # An explicit labelled grade in one line can still be qualified by
        # adjacent alternative wording. Preserve that contextual block and
        # abstain rather than publishing a context-free requirement.
        if family=='qualification':
            ordinal=target.block.ordinal
            selected=projection['blocks'][ordinal]
            for other in projection['blocks'][max(0,ordinal-1):ordinal+2]:
                if other['headings']!=selected['headings'] or other['kind']=='heading':
                    continue
                quote=cas.sofa_string[other['begin']:other['end']]
                if re.search(r'\b(?:or|unless|except|equivalent|alternative|alternatively|subject to)\b',quote,re.I):
                    if 'possible_alternative' not in reasons:
                        reasons.append('possible_alternative')
                    ev.append({'role':'context','start_offset':other['begin'],'end_offset':other['end'],
                               'offset_unit':'unicode_codepoint','exact_quote':quote,'field_path':other['field_path'],
                               'block_ordinal':other['ordinal'],'html_path':other['html_path']})
        bound.add(target.xmiID)
        candidates.append({'type':contract['detail'],'detail':detail,'evidence':ev,
                           'review_reasons':reasons})
    for m in mentions:
        if m.kind==target_kind and m.xmiID not in bound:
            unresolved.append({'reason':'unbound_or_unsupported_mention',
                               'evidence':[span(cas,projection,m,'target'),*heading_evidence(cas,projection,m)]})
    # Opposing classifications, multiple dates for one event, or ambiguous
    # alternatives remain review candidates, never silent exclusions.
    for c in candidates:
        d=c['detail']
        for other in candidates:
            e=other['detail']
            if family=='qualification':
                conflict=(d['classification_code']==e['classification_code'] and d['modality']!=e['modality']) or (
                    d['modality']==e['modality'] and d['classification_code']!=e['classification_code'])
            else:
                conflict=d['kind']==e['kind'] and d['normalised_value']!=e['normalised_value']
            if conflict and 'competing_readings' not in c['review_reasons']:
                c['review_reasons'].append('competing_readings')
    return {'candidates':candidates,'unresolved':unresolved,'status':projection['status']}
