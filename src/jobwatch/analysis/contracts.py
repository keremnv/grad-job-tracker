"""Validate the actual mapped subset of the packaged Ossie model and CAS plus Hamilton ancestry discipline."""
from copy import deepcopy
from functools import lru_cache
from importlib.resources import files
import re
import yaml

from .cas_analysis import typesystem
from .common import AnalysisError,digest
from .condition_cas import typesystem as condition_typesystem


@lru_cache(maxsize=1)
def _packaged():
    return yaml.safe_load(files(__package__).joinpath('graduate-job-watch.ossie.yaml').read_text())


def ontology():
    return deepcopy(_packaged())


@lru_cache(maxsize=1)
def _packaged_specs():
    # The packaged files cannot change during a process. Parsing them for every listing was most of a rerun's cost.
    return check_model(_packaged(),typesystem())


def enum_values(concepts,enum):
    rule=concepts[enum]['requires']
    if len(rule)!=1 or not re.fullmatch(enum+r" IN \('[a-z_]+'(?:, '[a-z_]+')*\)",rule[0]):
        raise AnalysisError('unsupported_ossie_enum')
    return re.findall(r"'([a-z_]+)'",rule[0])


def validate(graph,model=None,ts=None):
    specs=_packaged_specs() if model is None and ts is None else check_model(ontology() if model is None else model,typesystem() if ts is None else ts)
    check_graph(graph)
    return deepcopy(specs)


def check_model(model,ts):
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
         {'assertion':'Assertion','wording':'String','modality':'Modality','classification_code':'String','degree_level':'String','grade_comparator':'String'}, {'qualification_claim_id','assertion','wording','modality'}),
        ('timing','TimingClaim','kind','TimingKind',{'assertion':'Assertion','wording':'String','kind':'TimingKind',
          'earliest':'Date','latest':'Date','precision_label':'String','normalised_value':'String'},{'timing_claim_id','assertion','wording','kind'})]:
        rels=fields(detail,targets)
        if set(concepts[detail]['requires'])!={detail+'.'+key for key in required}:
            raise AnalysisError('ossie_required_field_mismatch')
        if any(x['multiplicity'] not in {'OneToOne','ManyToOne'} for x in rels.values()):
            raise AnalysisError('ossie_mapping_multiplicity_mismatch')
        rule=concepts[enum]['requires']
        values=enum_values(concepts,enum)
        outputs={'required','preferred'} if node=='qualification' else {'employment_start','closes'}
        if not outputs<=set(values):
            raise AnalysisError('ossie_mapping_vocabulary_mismatch')
        specs[node]={'detail':detail,'field':field,'choices':values,'fields':sorted(targets),
                     'contract_digest':digest([rels,rule,sorted(required)])}
    specs['conditions']=condition_spec(concepts,fields)
    return specs


def check_graph(graph):
    # Check actual Hamilton graph, not a duplicated dependency scheduler.
    expected={'projection':{'source_document'},'annotated_document':{'projection','source_document'},
       'qualification':{'projection','annotated_document','source_document','grade_codes','qualification_contract'},
       'timing':{'projection','annotated_document','source_document','timing_contract'},
       'education_document':{'projection','source_document'},
       'education':{'projection','education_document','source_document','grade_codes','qualification_contract'},
       'condition_document':{'projection','source_document'},
       'conditions':{'projection','condition_document','source_document','condition_mapping','condition_contract'},
       'direct_fields':{'source_document'}}
    for node,upstream in expected.items():
        actual={v.name for v in graph.what_is_upstream_of(node)}-{node}
        if actual!=upstream:
            raise AnalysisError('hamilton_dependency_contract_mismatch')


def condition_spec(concepts,fields):
    targets={'assertion':'Assertion','kind':'ConditionKind','modality':'Modality','availability':'Availability',
             'condition_text':'String','wording':'String'}
    rels=fields('ConditionClaim',targets)
    if set(concepts['ConditionClaim']['requires'])!={'ConditionClaim.'+k for k in ('condition_claim_id','assertion','kind','wording')}:
        raise AnalysisError('ossie_required_field_mismatch')
    if any(x['multiplicity'] not in {'OneToOne','ManyToOne'} for x in rels.values()):
        raise AnalysisError('ossie_mapping_multiplicity_mismatch')
    fields('Assertion',{'scope_text':'String'})
    statement=condition_typesystem().get_type('gjw.ConditionStatement')
    for feature,target in {'target':'gjw.Mention','cue':'gjw.Mention','qualifier':'gjw.Mention','scope':'gjw.Mention',
                           'prompt':'gjw.Mention','block':'gjw.SourceBlock','reading':'uima.cas.String'}.items():
        f=statement.get_feature(feature)
        if f is None or f.rangeType.name!=target:
            raise AnalysisError('cas_mapping_feature_mismatch')
    choices={'kind':enum_values(concepts,'ConditionKind'),'modality':enum_values(concepts,'Modality'),
             'availability':enum_values(concepts,'Availability')}
    return {'detail':'ConditionClaim','fields':sorted(targets),'choices':choices,
            'contract_digest':digest([rels,choices,sorted(concepts['ConditionClaim']['requires'])])}
