"""C2 types and narrow mention/binding rules. The grade dictionary is NOT an annotation input."""
from datetime import datetime
from importlib.resources import files
import io
import re
import cassis

from .common import AnalysisError

PREFIX='de.tudarmstadt.ukp.dkpro.core.api.segmentation.type.'
MONTHS='January|February|March|April|May|June|July|August|September|October|November|December'
PATTERN=re.compile(r'\b(?:\d{1,2}(?:st|nd|rd|th)?\s+)?(?:'+MONTHS+r')\s+20\d\d\b',re.I)
GRADE=re.compile(r'\b[12]:[12]\b')
LABELS={'required':'modality','preferred':'modality','start date':'event','application deadline':'event'}


def typesystem():
    ts=cassis.load_typesystem(io.BytesIO(files(__package__).joinpath('dkpro-structure.xml').read_bytes()))
    ts.create_type(name='gjw.ListItem',supertypeName=PREFIX+'Div')
    block=ts.create_type(name='gjw.SourceBlock',supertypeName='uima.tcas.Annotation')
    cue=ts.create_type(name='gjw.Cue',supertypeName='uima.tcas.Annotation')
    mention=ts.create_type(name='gjw.Mention',supertypeName='uima.tcas.Annotation')
    binding=ts.create_type(name='gjw.Binding',supertypeName='uima.tcas.Annotation')
    for typ,fields in [(block,{'fieldPath':'uima.cas.String','ordinal':'uima.cas.Integer',
                       'structure':PREFIX+'Div','heading':PREFIX+'Heading'}),
                       (cue,{'kind':'uima.cas.String','block':'gjw.SourceBlock'}),
                       (mention,{'kind':'uima.cas.String','value':'uima.cas.String','block':'gjw.SourceBlock'}),
                       (binding,{'cue':'gjw.Mention','target':'gjw.Mention'})]:
        for name,target in fields.items():
            ts.create_feature(domainType=typ,name=name,rangeType=target)
    return ts


def annotate(projection):
    ts=typesystem()
    cas=cassis.Cas(typesystem=ts)
    cas.sofa_string=projection['text']
    headings={}
    structures={'heading':PREFIX+'Heading','p':PREFIX+'Paragraph','li':'gjw.ListItem'}
    for b in projection['blocks']:
        structure=ts.get_type(structures[b['kind']])(begin=b['begin'],end=b['end'],divType=b['kind'])
        parent=headings[b['headings'][-1]] if b['headings'] else None
        block=ts.get_type('gjw.SourceBlock')(begin=b['begin'],end=b['end'],ordinal=b['ordinal'],
                 fieldPath=b['field_path'],structure=structure,heading=parent)
        cas.add(structure); cas.add(block)
        if b['kind']=='heading':
            headings[b['ordinal']]=structure
        # Preserve exact source spans for both bound and unbound mentions.
        body=block.get_covered_text()
        for kind,pattern in [('grade',GRADE),('date',PATTERN)]:
            for m in pattern.finditer(body):
                begin,end=block.begin+m.start(),block.begin+m.end()
                target=ts.get_type('gjw.Mention')(begin=begin,end=end,kind=kind,value=m[0],block=block)
                cas.add(target)
                prefix=body[:m.start()].rsplit('\n',1)[-1]
                label=re.fullmatch(r'(Required|Preferred|Start date|Application deadline)\s*:\s*(?:Midnight,\s*)?',prefix,re.I)
                if not label:
                    continue
                name=label[1].lower()
                k=LABELS[name]
                if (k,kind) not in {('modality','grade'),('event','date')}:
                    continue
                start=begin-len(prefix)
                mark=ts.get_type('gjw.Mention')(begin=start,end=start+len(label[1]),kind=k,value=name,block=block)
                cas.add(mark)
                cas.add(ts.get_type('gjw.Cue')(begin=mark.begin,end=mark.end,kind=k,block=block))
                cas.add(ts.get_type('gjw.Binding')(begin=start,end=end,cue=mark,target=target))
        for m in re.finditer(r'\b(?:equivalent experience|rolling basis|no deadline)\b',body,re.I):
            cas.add(ts.get_type('gjw.Cue')(begin=block.begin+m.start(),end=block.begin+m.end(),
                    kind='context_only',block=block))
    return {'xmi':cas.to_xmi(),'status':projection['status']}


def load(annotation,projection):
    cas=cassis.load_cas_from_xmi(io.BytesIO(annotation['xmi'].encode()),typesystem=typesystem())
    if cas.sofa_string!=projection['text']:
        raise AnalysisError('cas_projection_mismatch')
    return cas
