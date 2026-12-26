"""M3 persistence over M1/M2. Explicit invocation only; no live fetching or scheduler."""
import json
from uuid import uuid4
from .common import AnalysisError,bytes_digest,digest,pack
from . import condition_store,runtime
from jobwatch.postgres.evidence import encode_evidence


def load_source(conn,listing_version):
    """Pin the earliest valid M2 sighting and verify the exact raw member.
    
    Imported/legacy records are intentionally not treated as captured HTTP.
    No capture or source path is fabricated from a normalized posting.
    """
    row=conn.execute("""SELECT v.id,v.evidence,v.evidence_sha256,p.native_id,
        d.document_version_id,d.content_digest
        FROM jobwatch.posting_versions v JOIN jobwatch.postings p ON p.posting_key=v.posting_key
        JOIN jobwatch.document_versions d ON d.retained_posting_version_id=v.id
        JOIN jobwatch.listing_version_documents l ON l.listing_version_id=v.id AND l.documents_document_version_id=d.document_version_id
        WHERE v.id=%s AND p.provider='greenhouse' AND v.origin='collector'""",(listing_version,)).fetchone()
    if not row:
        raise AnalysisError('no_qualified_listing_document')
    raw=bytes(row['evidence'])
    if bytes_digest(raw)!=row['evidence_sha256'] or row['content_digest']!=row['evidence_sha256']:
        raise AnalysisError('retained_document_digest_mismatch')
    record=json.loads(raw)
    if str(record.get('id'))!=row['native_id']:
        raise AnalysisError('retained_member_identity_mismatch')
    capture=conn.execute("""SELECT c.captured_representation_id AS capture,p.stored_bytes,p.sha256
        FROM jobwatch.listing_observations o JOIN jobwatch.acquisition_runs r ON r.acquisition_run_id=o.run_ref
        JOIN jobwatch.coverage_assessments a ON a.coverage_assessment_id=o.coverage_ref AND a.run=r.acquisition_run_id
        JOIN jobwatch.coverage_evidence_captures ec ON ec.coverage_assessment_id=a.coverage_assessment_id
        JOIN jobwatch.captured_representations c ON c.captured_representation_id=ec.evidence_captures_captured_representation_id
        JOIN jobwatch.fetch_attempts f ON f.fetch_attempt_id=c.origin_attempt
        JOIN jobwatch.payloads p ON p.sha256=c.payload
        WHERE o.seen_version=%s AND o.outcome='seen' AND r.publication_status='published'
          AND a.capture_validity='valid' AND c.completeness='complete' AND c.kind='http_body'
          AND f.status_code=200 AND f.outcome='response'
        ORDER BY r.run_order,c.captured_representation_id LIMIT 1""",(listing_version,)).fetchone()
    if not capture:
        raise AnalysisError('no_qualified_capture')
    body=bytes(capture['stored_bytes'])
    if bytes_digest(body)!=capture['sha256']:
        raise AnalysisError('capture_digest_mismatch')
    board=json.loads(body)
    matches=[i for i,job in enumerate(board['jobs']) if isinstance(job,dict)
             and str(job.get('id'))==row['native_id'] and encode_evidence(job)==raw]
    if len(matches)!=1:
        raise AnalysisError('capture_member_mismatch')
    return {'listing_version':str(row['id']),'retained_document':row['document_version_id'],
            'capture':capture['capture'],'member_path':'/jobs/'+str(matches[0]),'record':record}


def _payload(conn,data):
    sha=bytes_digest(data)
    conn.execute("""INSERT INTO jobwatch.payloads(sha256,byte_length,stored_bytes)
        VALUES (%s,%s,%s) ON CONFLICT(sha256) DO NOTHING""",(sha,len(data),data))
    actual=conn.execute('SELECT stored_bytes FROM jobwatch.payloads WHERE sha256=%s',(sha,)).fetchone()
    if actual is None or bytes(actual['stored_bytes'])!=data:
        raise AnalysisError('artifact_payload_collision')
    return sha


def _doc(artifact,kind):
    return digest(['analysis-document',artifact,kind])


def _create_document(conn,meta,kind,body,parents):
    doc_id=_doc(meta['id'],kind)
    payload=_payload(conn,body)
    conn.execute("""INSERT INTO jobwatch.document_versions
      (document_version_id,content_digest,representation,payload,produced_by)
      VALUES (%s,%s,%s,%s,%s)""",(doc_id,payload,kind,payload,meta['id']))
    for parent in parents:
        conn.execute('INSERT INTO jobwatch.document_derivations VALUES (%s,%s)',(doc_id,parent))
    conn.execute('INSERT INTO jobwatch.listing_version_documents VALUES (%s,%s)',(meta['listing_version'],doc_id))
    return doc_id


def _locator(conn,source_id,projection_id,projection,span):
    start,end=span['start_offset'],span['end_offset']
    if (span['offset_unit']!='unicode_codepoint' or not 0<=start<end<=len(projection['text'])
            or projection['text'][start:end]!=span['exact_quote']):
        raise AnalysisError('evidence_quote_mismatch')
    ordinal=span['block_ordinal']
    if not 0<=ordinal<len(projection['blocks']):
        raise AnalysisError('evidence_block_mismatch')
    block=projection['blocks'][ordinal]
    if (not block['begin']<=start<end<=block['end'] or block['field_path']!=span['field_path']
            or block['html_path']!=span['html_path']):
        raise AnalysisError('evidence_block_mismatch')
    source_locator=digest(['source-field',source_id,span['field_path']])
    conn.execute("""INSERT INTO jobwatch.evidence_locators
        (evidence_locator_id,document,field_path,path_scheme) VALUES (%s,%s,%s,'json_pointer')
        ON CONFLICT(evidence_locator_id) DO NOTHING""",(source_locator,source_id,span['field_path']))
    locator=digest(['projected-span',projection_id,start,end,ordinal,span['field_path']])
    conn.execute("""INSERT INTO jobwatch.evidence_locators(evidence_locator_id,document,field_path,
      exact_quote,start_offset,end_offset,offset_unit,block_ordinal,path_scheme,source_locator)
      VALUES (%s,%s,%s,%s,%s,%s,'unicode_codepoint',%s,'json_pointer_and_block',%s)
      ON CONFLICT(evidence_locator_id) DO NOTHING""",
      (locator,projection_id,span['field_path'],span['exact_quote'],start,end,ordinal,source_locator))
    return locator


class PostgresStore:
    """Uses the existing local collector credential; no owner/online agent grants."""
    def __init__(self,collector,source):
        self.collector=collector
        self.source=source

    def _read(self,conn,meta):
        row=conn.execute("""SELECT a.listing_version,a.input_manifest,p.stored_bytes,p.sha256,
               t.definition_key,t.revision
            FROM jobwatch.analysis_artifacts a
            JOIN jobwatch.payloads p ON p.sha256=a.output
            JOIN jobwatch.transformation_executions e ON e.execution_id=a.execution
            JOIN jobwatch.transformations t ON t.transformation_id=e.operation
            WHERE a.artifact_id=%s""",(meta['id'],)).fetchone()
        if row is None:
            return None
        if (str(row['listing_version']),row['input_manifest'],row['definition_key'],row['revision'])!=(
                meta['listing_version'],meta['inputs'],meta['node'],meta['revision']):
            raise AnalysisError('artifact_identity_mismatch')
        raw=bytes(row['stored_bytes'])
        if bytes_digest(raw)!=row['sha256']:
            raise AnalysisError('artifact_digest_mismatch')
        actual_edges={x['upstream_artifact'] for x in conn.execute(
            'SELECT upstream_artifact FROM jobwatch.analysis_artifact_inputs WHERE artifact_id=%s',(meta['id'],))}
        if actual_edges!=self._edges(meta):
            raise AnalysisError('artifact_dependency_edge_mismatch')
        result=json.loads(raw)
        if pack(result)!=raw:
            raise AnalysisError('noncanonical_artifact')
        return result

    def lookup(self,meta):
        with self.collector._connection() as conn:
            return self._read(conn,meta)

    def save(self,meta,result,kwargs):
        data=pack(result)
        with self.collector._connection() as conn, conn.transaction():
            self.collector._actor(conn)
            # Lock only the immutable invocation key, not the source. Compute
            # UIMA and mappings outside this transaction. No network/inference.
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(meta['id'],))
            old=self._read(conn,meta)
            if old is not None:
                if pack(old)!=data:
                    raise AnalysisError('concurrent_artifact_disagreement')
                return 'reused'
            node=meta['node']
            operation=digest(['analysis-transformation',node,meta['revision']])
            conn.execute("""INSERT INTO jobwatch.transformations(transformation_id,definition_key,revision)
                VALUES (%s,%s,%s) ON CONFLICT(transformation_id) DO NOTHING""",(operation,node,meta['revision']))
            conn.execute("""INSERT INTO jobwatch.transformation_executions(execution_id,operation,executed_at)
                VALUES (%s,%s,clock_timestamp())""",(meta['id'],operation))
            self._publish(conn,meta,result,kwargs)
            self._artifact(conn,meta,data)
        return 'executed'

    def _publish(self,conn,meta,result,kwargs):
        node=meta['node']
        source_id=self.source['retained_document']
        parent_docs=[]
        for name,ref in meta['inputs'].items():
            if name=='source_document':
                parent_docs.append(source_id)
                if 'capture' in self.source:
                    conn.execute('INSERT INTO jobwatch.execution_input_captures VALUES (%s,%s)',
                                 (meta['id'],self.source['capture']))
            elif 'artifact' in ref:
                if name=='projection':
                    parent_docs.append(_doc(ref['artifact'],'projected_text'))
                elif name in {'annotated_document','education_document'}:
                    parent_docs.append(_doc(ref['artifact'],'uima_cas_xmi'))
                elif name=='condition_document' and kwargs[name]['xmi'] is not None:
                    parent_docs.append(_doc(ref['artifact'],'uima_cas_xmi'))
            else:
                if name in runtime.SHARED_INPUTS and _payload(conn,pack(kwargs[name]))!=ref['digest']:
                    raise AnalysisError('shared_input_digest_mismatch')
                conn.execute('INSERT INTO jobwatch.execution_reference_versions VALUES (%s,%s)',
                             (meta['id'],name+':'+ref['digest']))
        for parent in sorted(set(parent_docs)):
            conn.execute('INSERT INTO jobwatch.execution_input_documents VALUES (%s,%s)',(meta['id'],parent))
        if node=='projection':
            _create_document(conn,meta,'projected_text',result['text'].encode('utf-8'),[source_id])
        elif node in {'annotated_document','education_document'}:
            _create_document(conn,meta,'uima_cas_xmi',result['xmi'].encode('utf-8'),parent_docs)
        elif node=='condition_document':
            if result['xmi'] is not None:
                _create_document(conn,meta,'uima_cas_xmi',result['xmi'].encode('utf-8'),parent_docs)
        elif node=='conditions':
            projection_id=_doc(meta['inputs']['projection']['artifact'],'projected_text')
            condition_store.publish(conn,meta,result,lambda span: _locator(conn,source_id,projection_id,kwargs['projection'],span))
        elif node in {'qualification','timing','education'}:
            projection=kwargs['projection']
            projection_id=_doc(meta['inputs']['projection']['artifact'],'projected_text')
            self._claims(conn,meta,result,projection,projection_id)
    def _artifact(self,conn,meta,data):
        from psycopg.types.json import Jsonb
        payload=_payload(conn,data)
        columns='artifact_id,execution,listing_version,input_manifest,output'
        params=(meta['id'],meta['id'],meta['listing_version'],Jsonb(meta['inputs']),payload)
        if 'comparison_version' in meta:
            columns+=',comparison_version'
            params+=(meta['comparison_version'],)
        conn.execute('INSERT INTO jobwatch.analysis_artifacts('+columns+') VALUES ('+
                     ','.join(['%s']*len(params))+')',params)
        for upstream in sorted(self._edges(meta)):
            conn.execute('INSERT INTO jobwatch.analysis_artifact_inputs VALUES (%s,%s)',(meta['id'],upstream))

    def _edges(self,meta):
        return {ref['artifact'] for ref in meta['inputs'].values() if 'artifact' in ref}

    def _claims(self,conn,meta,result,projection,projection_id):
        # The full candidate envelope remains inspectable even for abstentions.
        # Only supported, non-review candidates enter typed Assertion tables.
        publish=[(i,c) for i,c in enumerate(result['candidates']) if not c['review_reasons']]
        if not publish:
            return
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('gjw:m3:assertion-order',0))")
        order=conn.execute('SELECT coalesce(max(record_order),0) AS n FROM jobwatch.assertions').fetchone()['n']
        for i,c in publish:
            detail=c['detail']
            aid=digest(['analysis-assertion',meta['id'],i])
            locators={_locator(conn,self.source['retained_document'],projection_id,projection,s)
                      for s in c['evidence']}
            if not locators or not {'cue','target','binding'}<=set(s['role'] for s in c['evidence']):
                raise AnalysisError('missing_claim_support')
            scope=' / '.join(s['exact_quote'] for s in c['evidence'] if s['role']=='heading') or None
            order+=1
            conn.execute("""INSERT INTO jobwatch.assertions(assertion_id,about,basis,produced_by,recorded_at,record_order,scope_text)
                VALUES (%s,%s,'system_interpretation',%s,clock_timestamp(),%s,%s)""",
                (aid,meta['listing_version'],meta['id'],order,scope))
            if c['type']=='QualificationClaim' and meta['node'] in {'qualification','education'}:
                conn.execute("""INSERT INTO jobwatch.qualification_claims
                    (qualification_claim_id,assertion,modality,wording,classification_code,degree_level,grade_comparator)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)""",(aid,aid,detail['modality'],detail['wording'],
                        detail.get('classification_code'),detail.get('degree_level'),detail.get('grade_comparator')))
            elif c['type']=='TimingClaim' and meta['node']=='timing':
                conn.execute("""INSERT INTO jobwatch.timing_claims(timing_claim_id,assertion,kind,wording,
                    earliest,latest,precision_label,normalised_value) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (aid,aid,detail['kind'],detail['wording'],detail.get('earliest'),detail.get('latest'),
                     detail['precision_label'],detail['normalised_value']))
            else:
                raise AnalysisError('unexpected_claim_detail')
            for lid in sorted(locators):
                conn.execute('INSERT INTO jobwatch.assertion_support VALUES (%s,%s)',(aid,lid))

    def failure(self,meta,reason):
        with self.collector._connection() as conn, conn.transaction():
            self.collector._actor(conn)
            conn.execute("""INSERT INTO jobwatch.analysis_failures(failure_id,listing_version,node,input_fingerprint,reason,recorded_at)
                VALUES (%s,%s,%s,%s,%s,clock_timestamp())""",
                (str(uuid4()),meta['listing_version'],meta['node'],meta['id'],reason))


def analyse_version(collector,listing_version,*,grade_codes=None,outputs=runtime.OUTPUTS):
    """Process one explicitly selected, already captured version. No acquisition."""
    with collector._connection() as conn:
        source=load_source(conn,listing_version)
    return runtime.run(PostgresStore(collector,source),source,grade_codes=grade_codes,outputs=outputs)


def load_retained_source(conn, listing_version):
    """Explicit local bridge; accepts retained native values or labelled index snapshots.

    Must run in a collector transaction. Never creates observations, fetches or
    captures; the immutable posting_versions row remains the evidence authority.
    """
    from .retained import source_from_row
    row = conn.execute("""SELECT v.id,v.evidence,v.evidence_sha256,v.origin,
        p.provider,p.board,p.native_id,s.region
        FROM jobwatch.posting_versions v JOIN jobwatch.postings p USING(posting_key)
        JOIN jobwatch.sources s ON s.id=v.source_id WHERE v.id=%s""", (listing_version,)).fetchone()
    if not row:
        raise AnalysisError('no_retained_listing_version')
    source = source_from_row(row)
    representation = ('retained_legacy_index_snapshot' if row['origin']=='legacy_index'
                      else 'retained_parsed_provider_record')
    conn.execute("""INSERT INTO jobwatch.document_versions
        (document_version_id,content_digest,representation,retained_posting_version_id)
        VALUES (%s,%s,%s,%s) ON CONFLICT(retained_posting_version_id) DO NOTHING""",
        (source['retained_document'],row['evidence_sha256'],representation,row['id']))
    doc = conn.execute("""SELECT document_version_id,content_digest,representation
        FROM jobwatch.document_versions WHERE retained_posting_version_id=%s""", (row['id'],)).fetchone()
    if doc is None or doc['content_digest']!=row['evidence_sha256'] or doc['representation']!=representation:
        raise AnalysisError('retained_document_digest_or_kind_mismatch')
    # Existing M1/M2 document IDs are preserved, not replaced.
    source['retained_document'] = doc['document_version_id']
    conn.execute("""INSERT INTO jobwatch.listing_version_documents VALUES (%s,%s)
        ON CONFLICT DO NOTHING""", (row['id'],doc['document_version_id']))
    return source


def analyse_retained_version(collector, listing_version, *, grade_codes=None, outputs=runtime.OUTPUTS, condition_mapping=None):
    """Opt-in retained-only replay. Unlike analyse_version, makes no capture claim."""
    if not outputs or not set(outputs)<=set(runtime.AVAILABLE):
        raise AnalysisError('unsupported_analysis_output')
    with collector._connection() as conn, conn.transaction():
        collector._actor(conn)
        source = load_retained_source(conn, listing_version)
    return runtime.run(PostgresStore(collector,source), source, grade_codes=grade_codes,outputs=outputs,condition_mapping=condition_mapping)


def replay_retained_versions(collector, manifest, *, grade_codes=None):
    """One explicitly frozen batch, at most 500 versions; safe to resume.

    Validate the whole digest manifest before any write. Capture-backed and
    retained-only routes are explicit, never fallback on a failed capture.
    Operational/DB faults stop the batch; known source validation failures
    and Hamilton branch failures are returned per version.
    """
    from uuid import UUID
    from collections import Counter
    import re
    if not isinstance(manifest,(list,tuple)) or not 1<=len(manifest)<=500:
        raise AnalysisError('invalid_replay_batch')
    chosen={}
    for entry in manifest:
        if not isinstance(entry,dict) or set(entry)!={'version_id','evidence_sha256','route'}:
            raise AnalysisError('invalid_replay_manifest')
        try:
            version=str(UUID(str(entry['version_id'])))
        except (ValueError,TypeError,AttributeError) as exc:
            raise AnalysisError('invalid_replay_manifest') from exc
        sha,route=entry['evidence_sha256'],entry['route']
        if (version in chosen or not isinstance(sha,str) or not re.fullmatch('[0-9a-f]{64}',sha)
                or route not in ('qualified_capture','retained_only')):
            raise AnalysisError('invalid_replay_manifest')
        chosen[version]=(sha,route)
    with collector._connection() as conn:
        actual={str(r['id']):r['evidence_sha256'] for r in conn.execute(
            'SELECT id,evidence_sha256 FROM jobwatch.posting_versions WHERE id=ANY(%s::uuid[])',(list(chosen),))}
    if actual!={v:sha for v,(sha,_) in chosen.items()}:
        raise AnalysisError('replay_manifest_digest_mismatch')
    outcomes=[]
    for version,(sha,route) in chosen.items():
        analyse=analyse_version if route=='qualified_capture' else analyse_retained_version
        try:
            result=analyse(collector,version,grade_codes=grade_codes)
            outcomes.append({'version_id':version,'evidence_sha256':sha,'route':route,
                 'outcome':'partial_or_failed' if result['failures'] else 'completed',
                 'failures':result['failures'],'executions':result['executions']})
        except AnalysisError as exc:
            outcomes.append({'version_id':version,'evidence_sha256':sha,'route':route,
                             'outcome':'source_failed','reason':str(exc)})
    return {'counts':dict(Counter(r['outcome'] for r in outcomes)),'versions':outcomes}
