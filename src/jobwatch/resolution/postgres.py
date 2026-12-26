"""Shadow resolution over the same durable artifacts, public version fields only."""
import json
from uuid import UUID,uuid4
from jobwatch.analysis.common import AnalysisError,bytes_digest,digest,pack
from jobwatch.analysis.postgres import PostgresStore
from . import matching,runtime

PUBLIC_SELECT="""SELECT v.id,v.posting_key,v.company,v.title,v.location_text,v.posting_url,
    v.description_text,v.origin,v.evidence_sha256,a.application_url,
    CASE WHEN starts_with(v.posting_key,'workday:') THEN v.extra_fields #>> '{workday,cross_site_key}' END AS cross_site_key
    FROM jobwatch.posting_versions v LEFT JOIN jobwatch.listing_version_application_urls a
      ON a.listing_version_id=v.id WHERE v.id=ANY(%s::uuid[])"""


def _timing(conn,vid,aid):
    r=conn.execute("""SELECT a.listing_version,a.comparison_version,t.definition_key,p.stored_bytes,p.sha256
        FROM jobwatch.analysis_artifacts a JOIN jobwatch.payloads p ON p.sha256=a.output
        JOIN jobwatch.transformation_executions e ON e.execution_id=a.execution
        JOIN jobwatch.transformations t ON t.transformation_id=e.operation
        WHERE a.artifact_id=%s""",(aid,)).fetchone()
    if not r or str(r['listing_version'])!=vid or r['comparison_version'] is not None or r['definition_key']!='timing':
        raise AnalysisError('wrong_resolution_evidence_artifact')
    raw=bytes(r['stored_bytes'])
    value=json.loads(raw)
    if bytes_digest(raw)!=r['sha256'] or pack(value)!=raw:
        raise AnalysisError('bad_resolution_evidence_artifact')
    return {'artifact':aid,'node':'timing','output_digest':r['sha256'],'value':value}


def load_records(conn,versions,*,timing_artifacts=None):
    versions=[str(UUID(str(v))) for v in versions]
    if len(versions)>matching.MAX_POPULATION+1 or len(set(versions))!=len(versions):
        raise AnalysisError('invalid_version_scope')
    timing_artifacts=timing_artifacts or {}
    if not set(timing_artifacts)<=set(versions):
        raise AnalysisError('unrequested_timing_artifact')
    rows={}
    for r in conn.execute(PUBLIC_SELECT,(versions,)):
        vid=str(r['id'])
        desc=r['description_text'] or ''
        record={'version':vid,'key':r['posting_key'],'cross_site_key':r['cross_site_key'] or '','company':r['company'],'title':r['title'],
                'location':r['location_text'],'url':r['posting_url'],'application_url':r['application_url'] or '',
                'description':desc[:matching.MAX_TEXT],'description_truncated':len(desc)>matching.MAX_TEXT,
                'origin':r['origin'],'evidence_digest':r['evidence_sha256'],
                'artifacts':[_timing(conn,vid,timing_artifacts[vid])] if vid in timing_artifacts else []}
        rows[vid]=matching.validate_record(record)
    if set(rows)!=set(versions):
        raise AnalysisError('missing_resolution_versions')
    return [rows[v] for v in versions]


class ResolutionStore(PostgresStore):
    def __init__(self,collector):
        self.collector=collector

    def _edges(self,meta):
        return super()._edges(meta)|{a['artifact'] for ref in meta['inputs'].values() for a in ref.get('analysis_refs',[])}

    def _population(self,meta):
        return ({r['version'] for r in meta['inputs'].get('population',{}).get('value',[])} |
                {v for a in meta['inputs'].get('assessments',{}).get('value',[]) for v in (a['left'],a['right'])})-{meta['listing_version']}

    def _read(self,conn,meta):
        result=super()._read(conn,meta)
        if result is None:
            return None
        row=conn.execute('SELECT comparison_version FROM jobwatch.analysis_artifacts WHERE artifact_id=%s',(meta['id'],)).fetchone()
        actual=str(row['comparison_version']) if row['comparison_version'] is not None else None
        if actual!=meta['comparison_version']:
            raise AnalysisError('wrong_resolution_comparison')
        members={str(r['population_version']) for r in conn.execute(
            'SELECT population_version FROM jobwatch.analysis_artifact_population WHERE artifact_id=%s',(meta['id'],))}
        if members!=self._population(meta):
            raise AnalysisError('wrong_resolution_population')
        return result

    def _publish(self,conn,meta,result,kwargs):
        # Validate actual public records against immutable DB versions. Never
        # create fake capture/document rows for legacy retained evidence.
        if meta['node']=='candidate_set':
            supplied=[kwargs['query'],*kwargs['population']]
            actual=load_records(conn,[x['version'] for x in supplied])
            if supplied!=[matching.compact(x) for x in actual]:
                raise AnalysisError('candidate_population_mismatch')
        elif meta['node']=='reconciliation':
            for item in kwargs['assessments']:
                if item!=load_assessment(conn,item['artifact']):
                    raise AnalysisError('reconciliation_assessment_mismatch')
        elif 'left' in kwargs:
            sides=[kwargs['left'],kwargs['right']]
            ids={r['version']:r['artifacts'][0]['artifact'] for r in sides if r['artifacts']}
            if sides!=load_records(conn,[r['version'] for r in sides],timing_artifacts=ids):
                raise AnalysisError('comparison_evidence_mismatch')
        # Record reference snapshots and any real original documents consumed.
        docs=set()
        for name,ref in meta['inputs'].items():
            if 'value' in ref:
                conn.execute('INSERT INTO jobwatch.execution_reference_versions VALUES (%s,%s)',
                             (meta['id'],name+':'+ref['digest']))
                if name in ('left','right','query'):
                    vid=ref['value']['version']
                    docs.update(r['document_version_id'] for r in conn.execute(
                      '''SELECT document_version_id FROM jobwatch.document_versions
                         WHERE retained_posting_version_id=%s''',(vid,)))
        for d in sorted(docs):
            conn.execute('INSERT INTO jobwatch.execution_input_documents VALUES (%s,%s)',(meta['id'],d))

    def _artifact(self,conn,meta,data):
        super()._artifact(conn,meta,data)
        for v in sorted(self._population(meta)):
            conn.execute('INSERT INTO jobwatch.analysis_artifact_population VALUES (%s,%s)',(meta['id'],v))

    def failure(self,meta,reason):
        with self.collector._connection() as conn,conn.transaction():
            self.collector._actor(conn)
            conn.execute("""INSERT INTO jobwatch.analysis_failures(failure_id,listing_version,node,input_fingerprint,reason,recorded_at,comparison_version)
                VALUES (%s,%s,%s,%s,%s,clock_timestamp(),%s)""",
                (str(uuid4()),meta['listing_version'],meta['node'],meta['id'],reason,meta['comparison_version']))


def generate_candidates(collector,query_version,population_versions=None,*,block_policy=None):
    """Pin one explicitly bounded snapshot; includes all current postings, not just priority."""
    query_version=str(UUID(str(query_version)))
    with collector._connection() as conn,conn.transaction():
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        if population_versions is None:
            population_versions=[str(r['current_version_id']) for r in conn.execute(
                """SELECT current_version_id FROM jobwatch.postings WHERE current_version_id<>%s
                ORDER BY current_version_id LIMIT %s""",(query_version,matching.MAX_POPULATION+1))]
        records=load_records(conn,[query_version,*population_versions])
    return runtime.generate(ResolutionStore(collector),records[0],records[1:],block_policy=block_policy)


def assess_pair(collector,left,right,relation,*,timing_artifacts=None,**options):
    with collector._connection() as conn,conn.transaction():
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        records=load_records(conn,[left,right],timing_artifacts=timing_artifacts)
    return runtime.pair(ResolutionStore(collector),*records,relation,**options)


def load_assessment(conn,aid):
    row=conn.execute('''SELECT a.listing_version,a.comparison_version,t.definition_key,p.stored_bytes,p.sha256
      FROM jobwatch.analysis_artifacts a JOIN jobwatch.payloads p ON p.sha256=a.output
      JOIN jobwatch.transformation_executions e ON e.execution_id=a.execution
      JOIN jobwatch.transformations t ON t.transformation_id=e.operation
      WHERE a.artifact_id=%s''',(aid,)).fetchone()
    if row is None or row['definition_key'] not in ('deterministic_assessment','hybrid_assessment') or row['comparison_version'] is None:
        raise AnalysisError('not_a_pair_assessment')
    raw=bytes(row['stored_bytes'])
    value=json.loads(raw)
    if bytes_digest(raw)!=row['sha256'] or pack(value)!=raw:
        raise AnalysisError('assessment_payload_mismatch')
    return {'left':str(row['listing_version']),'right':str(row['comparison_version']),
            'artifact':aid,'output_digest':row['sha256'],'value':value}


def reconcile(collector,query_version,assessment_ids,relation):
    with collector._connection() as conn:
        records=[load_assessment(conn,aid) for aid in assessment_ids]
    return runtime.reconcile(ResolutionStore(collector),str(UUID(str(query_version))),records,relation)
