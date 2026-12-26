"""Validate the actual mapped subset of Ossie v0.3 and CAS plus Hamilton ancestry discipline."""
from importlib.resources import files
import re
import yaml

from .cas_analysis import typesystem
from .common import AnalysisError,digest


def ontology():
    return yaml.safe_load(files(__package__).joinpath('graduate-job-watch.ossie.yaml').read_text())


def validate(graph,model=None,ts=None):
    model=ontology() if model is None else model
    ts=typesystem() if ts is None else ts
    concepts={x['name']:x for x in model['concepts']}
    def fields(name,expected):
        rels={r['name']:r for r in concepts[name]['relationships']}
        for key,target in expected.items():
            if [x['concept'] for x in rels.get(key,{}).get('roles',[])]!=[target]:
                raise AnalysisError('ossie_mapping_field_mismatch')
        return {k:rels[k] for k in expected}
    fields('Assertion',{'about':'ListingVersion','support':'EvidenceLocator','produced_by':'Execution'})
    fields('EvidenceLocator',{'document':'DocumentVersion','exact_quote':'String','start_offset':'Integer',
                              'end_offset':'Integer','offset_unit':'String','source_locator':'EvidenceLocator'})
    fields('AnalysisArtifact',{'execution':'Execution','listing_version':'ListingVersion','output':'Payload','input_manifest':'String','upstream':'AnalysisArtifact'})
    fields('AnalysisFailure',{'listing_version':'ListingVersion','node':'String','input_fingerprint':'String','reason':'String','recorded_at':'DateTime'})
    for kind,feature,target in [('gjw.Binding','cue','gjw.Mention'),('gjw.Binding','target','gjw.Mention'),
            ('gjw.Mention','kind','uima.cas.String'),('gjw.Mention','value','uima.cas.String'),
            ('gjw.Mention','block','gjw.SourceBlock'),('gjw.SourceBlock','ordinal','uima.cas.Integer'),
            ('gjw.SourceBlock','fieldPath','uima.cas.String')]:
        f=ts.get_type(kind).get_feature(feature)
        if f is None or f.rangeType.name!=target:
            raise AnalysisError('cas_mapping_feature_mismatch')
    specs={}
    for node,detail,field,enum,targets,required in [
        ('qualification','QualificationClaim','modality','Modality',
         {'assertion':'Assertion','wording':'String','modality':'Modality','classification_code':'String'}, {'qualification_claim_id','assertion','wording','modality'}),
        ('timing','TimingClaim','kind','TimingKind',{'assertion':'Assertion','wording':'String','kind':'TimingKind',
          'earliest':'Date','latest':'Date','precision_label':'String','normalised_value':'String'},{'timing_claim_id','assertion','wording','kind'})]:
        rels=fields(detail,targets)
        if set(concepts[detail]['requires'])!={detail+'.'+key for key in required}:
            raise AnalysisError('ossie_required_field_mismatch')
        if any(x['multiplicity'] not in {'OneToOne','ManyToOne'} for x in rels.values()):
            raise AnalysisError('ossie_mapping_multiplicity_mismatch')
        rule=concepts[enum]['requires']
        if len(rule)!=1 or not re.fullmatch(enum+r" IN \('[a-z_]+'(?:, '[a-z_]+')*\)",rule[0]):
            raise AnalysisError('unsupported_ossie_enum')
        values=re.findall(r"'([a-z_]+)'",rule[0])
        outputs={'required','preferred'} if node=='qualification' else {'employment_start','closes'}
        if not outputs<=set(values):
            raise AnalysisError('ossie_mapping_vocabulary_mismatch')
        specs[node]={'detail':detail,'field':field,'choices':values,'fields':sorted(targets),
                     'contract_digest':digest([rels,rule,sorted(required)])}
    # Check actual Hamilton graph, not a duplicated dependency scheduler.
    expected={'projection':{'source_document'},'annotated_document':{'projection','source_document'},
       'qualification':{'projection','annotated_document','source_document','grade_codes','qualification_contract'},
       'timing':{'projection','annotated_document','source_document','timing_contract'},
       'direct_fields':{'source_document'}}
    for node,upstream in expected.items():
        actual={v.name for v in graph.what_is_upstream_of(node)}-{node}
        if actual!=upstream:
            raise AnalysisError('hamilton_dependency_contract_mismatch')
    return specs
