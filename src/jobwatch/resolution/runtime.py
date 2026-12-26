"""Reuse M3's actual Hamilton lifecycle, invocation cache and commit reconciliation."""
from importlib.metadata import version, PackageNotFoundError
from importlib.resources import files
from hamilton import driver
from jobwatch.analysis.runtime import DurableExecution
from jobwatch.analysis.common import AnalysisError,digest,bytes_digest,pack
from . import nodes,matching

NODES=('candidate_set','deterministic_assessment','jev_question','hybrid_assessment','reconciliation')


def revisions():
    here=files(__package__)
    # Conservative source revisions. Threshold/receipt and population changes
    # remain precisely scoped by actual Hamilton kwargs.
    shared={k:bytes_digest(here.joinpath(k).read_bytes()) for k in ('runtime.py','matching.py','nodes.py','postgres.py')}
    shared.update({'analysis/'+k:bytes_digest(files('jobwatch.analysis').joinpath(k).read_bytes())
                   for k in ('runtime.py','postgres.py','common.py')})
    index = {'code': bytes_digest(here.joinpath('word_index.py').read_bytes())}
    for library in ('numpy','scipy','scikit-learn'):
        try:
            index[library] = version(library)
        except PackageNotFoundError:
            index[library] = None
    return {n:digest([n,shared,version('apache-hamilton'),index if n=='candidate_set' else None]) for n in NODES}


class ResolutionExecution(DurableExecution):
    def __init__(self,store,focus,comparison=None):
        self.store=store
        self.focus=focus
        self.comparison=comparison
        self.revisions=revisions()
        self.events=[]
        self.visited={}

    def invocation(self,node_name,node_kwargs):
        inputs={}
        for name,value in sorted(node_kwargs.items()):
            if name in NODES:
                parent=self.visited.get(name)
                if parent is None or parent['output_digest']!=digest(value):
                    raise AnalysisError('missing_actual_resolution_dependency')
                inputs[name]={'artifact':parent['id'],'output_digest':parent['output_digest']}
            else:
                inputs[name]={'value':value,'digest':digest(value)}
                if name in ('left','right','assessments'):
                    refs=value if name=='assessments' else value['artifacts']
                    inputs[name]['analysis_refs']=[{'artifact':a['artifact'],'output_digest':a['output_digest']} for a in refs]
        meta={'listing_version':self.focus,'comparison_version':self.comparison,'node':node_name,
              'revision':self.revisions[node_name],'inputs':inputs}
        if len(pack(meta))>32*1024*1024:
            raise AnalysisError('resolution_input_manifest_limit')
        return meta


def _run(store,focus,comparison,target,inputs):
    adapter=ResolutionExecution(store,focus,comparison)
    graph=driver.Builder().with_modules(nodes).with_adapters(adapter).build()
    # No own graph traversal. Need only the requested output.
    result=graph.execute([target],inputs=inputs)[target]
    return result,adapter.events


def generate(store,query,population,*,block_policy=None):
    q=matching.compact(query)
    p=sorted((matching.compact(r) for r in population),key=lambda r:r['version'])
    return _run(store,q['version'],None,'candidate_set',{'query':q,'population':p,
                'block_policy':dict(matching.BLOCK_POLICY if block_policy is None else block_policy)})


def pair(store,left,right,relation,*,target='deterministic_assessment',model_config=None,
         response_receipt=None,threshold_policy=None):
    matching.validate_record(left);matching.validate_record(right)
    if left['version']==right['version'] or target not in NODES[1:4] or relation not in matching.RELATIONS:
        raise AnalysisError('invalid_resolution_pair')
    left,right=sorted((left,right),key=lambda r:r['version'])
    inputs={'left':left,'right':right,'relation':relation,'rule_policy':dict(matching.RULE_POLICY),
            'model_config':model_config,'response_receipt':response_receipt,
            'threshold_policy':dict(matching.MODEL_POLICY if threshold_policy is None else threshold_policy)}
    return _run(store,left['version'],right['version'],target,inputs)


def reconcile(store,query_version,assessments,relation):
    if len(assessments)>1000:
        raise AnalysisError('resolution_assessment_limit')
    return _run(store,query_version,None,'reconciliation',{'query_version':query_version,
                'assessments':sorted(assessments,key=lambda a:(a['left'],a['right'])), 'relation':relation})
