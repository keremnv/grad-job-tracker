"""Hamilton lifecycle integration: persist/reuse content-addressed node executions.

Hamilton schedules nodes and supplies actual kwargs. This adapter does not
traverse or execute another DAG; it checks the durable result for that invocation.
"""
from functools import lru_cache
from importlib.metadata import version
from importlib.resources import files
import inspect

from hamilton import driver
from hamilton.lifecycle import NodeExecutionMethod

from . import nodes, contracts
from .common import AnalysisError,bytes_digest,digest,pack
from .condition_mappings import MAPPING as CONDITION_MAPPING

DEFAULT_GRADES={'2:1':'UK_2_1','2:2':'UK_2_2'}
OUTPUTS=('qualification','timing','direct_fields')
# Conditions need the v0.6 columns, so callers ask for them by name; default runs are unchanged.
AVAILABLE=(*OUTPUTS,'conditions','education')
# Versioned tables shared by every listing: stored once as a payload and referenced by digest.
SHARED_INPUTS=('condition_mapping','condition_contract')
MODULES={
    'projection':('projection.py',),
    'annotated_document':('cas_analysis.py','dkpro-structure.xml'),
    'qualification':('mappings.py','cas_analysis.py','dkpro-structure.xml','contracts.py'),
    'timing':('mappings.py','cas_analysis.py','dkpro-structure.xml','contracts.py'),
    'direct_fields':('projection.py',),
    'condition_document':('condition_cas.py','cas_analysis.py','dkpro-structure.xml'),
    'education_document':('education.py','condition_cas.py','mappings.py','cas_analysis.py','dkpro-structure.xml'),
    'education':('education.py','condition_cas.py','mappings.py','cas_analysis.py','dkpro-structure.xml','contracts.py'),
    'conditions':('condition_mappings.py','condition_cas.py','condition_store.py','cas_analysis.py','dkpro-structure.xml','contracts.py'),
}
LIBS={'education_document':('dkpro-cassis',),'education':('dkpro-cassis','PyYAML'),'projection':('beautifulsoup4',),'annotated_document':('dkpro-cassis',),
      'qualification':('dkpro-cassis','PyYAML'),'timing':('dkpro-cassis','PyYAML'),'direct_fields':('beautifulsoup4',),
      'condition_document':('dkpro-cassis',),'conditions':('dkpro-cassis','PyYAML')}


@lru_cache(maxsize=1)
def revisions():
    package=files(__package__)
    return {node:digest({'node':inspect.getsource(getattr(nodes,node)),
                         'code':{f:bytes_digest(package.joinpath(f).read_bytes())
                                 for f in (*dependencies,'common.py','runtime.py','postgres.py','retained.py')},
                         'libraries':{n:version(n) for n in (*LIBS[node],'apache-hamilton')}})
            for node,dependencies in MODULES.items()}


class DurableExecution(NodeExecutionMethod):
    def __init__(self,store,source_document):
        self.store=store
        self.source=source_document
        self.revisions=revisions()
        self.events=[]
        self.visited={}

    def invocation(self,node_name,node_kwargs):
        manifest={}
        for name,value in sorted(node_kwargs.items()):
            if name in MODULES:
                parent=self.visited.get(name)
                if parent is None or parent['output_digest']!=digest(value):
                    raise AnalysisError('missing_actual_upstream_execution')
                manifest[name]={'artifact':parent['id'],'output_digest':parent['output_digest']}
            elif name=='source_document':
                # The immutable parsed record is already stored. Record the
                # exact chosen capture/member pointer, not another raw copy.
                manifest[name]={'digest':digest(value),'document':value['retained_document']}
                if 'capture' in value:
                    manifest[name].update(capture=value['capture'],member_path=value['member_path'])
                else:
                    manifest[name].update(evidence_origin=value['evidence_origin'],
                        evidence_digest=value['evidence_digest'],provider=value['provider'],
                        source_fields=[list(x) for x in value['source_fields']])
            elif name in SHARED_INPUTS:
                manifest[name]={'digest':digest(value)}
            else:
                manifest[name]={'digest':digest(value),'value':value}
        meta={'listing_version':self.source['listing_version'],'node':node_name,
              'revision':self.revisions[node_name],'inputs':manifest}
        return meta

    def run_to_execute_node(self,*,node_name,node_tags,node_callable,node_kwargs,
                            task_id,is_expand,is_collect,**future_kwargs):
        if node_name not in self.revisions or is_expand or is_collect:
            raise AnalysisError('unsupported_analysis_node')
        meta=self.invocation(node_name,node_kwargs)
        meta['id']=digest(meta)
        try:
            existing=self.store.lookup(meta)
            if existing is not None:
                result=existing
                disposition='reused'
            else:
                result=node_callable(**node_kwargs)
                if len(pack(result)) > 32 * 1024 * 1024:
                    raise AnalysisError("analysis_artifact_size_limit")
                # Store is responsible for atomically committing output and
                # resulting documents/assertions, with conflict reconciliation.
                try:
                    disposition=self.store.save(meta,result,node_kwargs)
                except Exception:
                    # Lost commit acknowledgement: reconnect/read the exact
                    # invocation. Never duplicate outputs or assume failure.
                    committed=self.store.lookup(meta)
                    if committed is None or pack(committed)!=pack(result):
                        raise
                    disposition='reconciled' 
            self.visited[node_name]={'id':meta['id'],'output_digest':digest(result)}
            self.events.append({'node':node_name,'id':meta['id'],'outcome':disposition})
            return result
        except Exception as exc:
            self.store.failure(meta,'analysis_validation_failed' if isinstance(exc,AnalysisError) else 'node_execution_failed')
            self.events.append({'node':node_name,'id':meta['id'],'outcome':'failed'})
            raise


def run(store,source_document,*,grade_codes=None,outputs=OUTPUTS,condition_mapping=None):
    if not outputs or not set(outputs)<=set(AVAILABLE):
        raise AnalysisError('unsupported_analysis_output')
    grade_codes=dict(DEFAULT_GRADES if grade_codes is None else grade_codes)
    if any(not isinstance(k,str) or not isinstance(v,str) or not v.strip() for k,v in grade_codes.items()):
        raise AnalysisError('invalid_grade_dictionary')
    adapter=DurableExecution(store,source_document)
    graph=driver.Builder().with_modules(nodes).with_adapters(adapter).build()
    specs=contracts.validate(graph)
    inputs={'source_document':source_document,'grade_codes':grade_codes,
            'qualification_contract':specs['qualification'],'timing_contract':specs['timing'],
            'condition_contract':specs['conditions'],
            'condition_mapping':CONDITION_MAPPING if condition_mapping is None else condition_mapping}
    results,failures={},{}
    # Independent branches can finish even if one mapping fails; Hamilton
    # computes ancestors each time, durable results prevent repeated work.
    for target in outputs:
        adapter.visited={}
        try:
            results.update(graph.execute([target],inputs=inputs))
        except Exception:
            failures[target]='analysis_failed'
    return {'results':results,'failures':failures,'executions':adapter.events}
