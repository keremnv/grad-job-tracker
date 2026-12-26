"""M2 adapters between bounded HTTP receipts and the existing source-locked publisher."""
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from uuid import uuid4

from . import acquisition_http as http
from .collection import REQUESTS, fetch

MARKER = 'http_acquisition'


def _now(conn):
    return conn.execute('SELECT clock_timestamp() AS at').fetchone()['at']


def enabled(details):
    return details.get(MARKER) == http.POLICY


def register(conn, row):
    """Atomic with operational registration. No network."""
    from .publisher import CollectionError
    entry = row['details']['source']
    if entry['provider'] != 'greenhouse' or row['request_version'] != REQUESTS['greenhouse']:
        raise CollectionError('Capture mode supports the current Greenhouse contract only', row['id'])
    definition = http.scope(entry, row['request_version'])
    plan_key = f"greenhouse-enumeration:{row['source_id']}"
    revision = http.key(http.POLICY, definition, http.REQUEST_LIMIT, http.BYTE_LIMIT, http.TIME_LIMIT_MS)
    plan = http.key(plan_key, revision)
    scope_key = f"greenhouse:{entry['board'].lower()}"
    conn.execute("""INSERT INTO jobwatch.acquisition_plans
        (acquisition_plan_id,plan_key,revision,mode,source,scope_key,scope_definition,
         contract_revision,request_limit,byte_limit,time_limit_ms)
        VALUES (%s,%s,%s,'enumeration',%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT(acquisition_plan_id) DO NOTHING""",
        (plan, plan_key, revision, row['source_id'], scope_key, definition,
         row['request_version'], http.REQUEST_LIMIT, http.BYTE_LIMIT, http.TIME_LIMIT_MS))
    existing = conn.execute('SELECT * FROM jobwatch.acquisition_plans WHERE acquisition_plan_id=%s', (plan,)).fetchone()
    if (existing['source'], existing['scope_definition'], existing['contract_revision'],
            existing['request_limit'], existing['byte_limit'], existing['time_limit_ms']) != (
            row['source_id'], definition, row['request_version'], http.REQUEST_LIMIT, http.BYTE_LIMIT, http.TIME_LIMIT_MS):
        raise CollectionError('Acquisition plan mismatch', row['id'])
    if row['status'] == 'running':
        conn.execute("""INSERT INTO jobwatch.acquisition_runs
         (acquisition_run_id,plan,scope_key,scope_definition,run_order,status,publication_status,
          registered_at,started_at,collection_run_id,source_id)
         VALUES (%s,%s,%s,%s,%s,'running','pending',%s,%s,%s,%s)
         ON CONFLICT(acquisition_run_id) DO NOTHING""",
         (str(row['id']), plan, scope_key, definition, row['run_order'], row['started_at'],
          row['started_at'], row['id'], row['source_id']))
    extension = conn.execute('SELECT plan,run_order,source_id FROM jobwatch.acquisition_runs WHERE acquisition_run_id=%s',
                             (str(row['id']),)).fetchone()
    if not extension or (extension['plan'], extension['run_order'], extension['source_id']) != (plan,row['run_order'],row['source_id']):
        raise CollectionError('Acquisition registration mismatch', row['id'])


@dataclass(frozen=True)
class Prior:
    capture: str
    metadata: dict
    body: bytes


@dataclass(frozen=True)
class Receipt:
    attempt: str
    capture: str | None
    at: object


def _header(meta, name):
    try:
        return http.single(meta, name)
    except http.CaptureError:
        return None


class Store:
    def __init__(self, collector, run):
        self.collector, self.run = collector, run
        self.rid = str(run.id)
        self.uri = http.endpoint(run.metadata['source'])
        self.resource = http.key('http-resource', self.uri)
        self.variant = http.variant(self.uri)
        self.count = 0
        self.receipt = None

    def prior(self):
        # Only the same source, plan and request variant, with a previously
        # published, positively validated complete 200 body. No failure cache.
        with self.collector._connection() as conn:
            row = conn.execute("""SELECT c.captured_representation_id AS capture,c.capture_metadata,
                  p.stored_bytes,p.sha256
                FROM jobwatch.acquisition_runs newest
                JOIN jobwatch.acquisition_runs old ON old.plan=newest.plan AND old.run_order<newest.run_order
                JOIN jobwatch.coverage_assessments a ON a.run=old.acquisition_run_id
                JOIN jobwatch.coverage_evidence_captures ec ON ec.coverage_assessment_id=a.coverage_assessment_id
                JOIN jobwatch.captured_representations c ON c.captured_representation_id=ec.evidence_captures_captured_representation_id
                JOIN jobwatch.fetch_attempts f ON f.fetch_attempt_id=c.origin_attempt
                JOIN jobwatch.payloads p ON p.sha256=c.payload
                WHERE newest.acquisition_run_id=%s AND old.publication_status='published'
                  AND a.capture_validity='valid' AND c.resource=%s AND c.variant_key=%s
                  AND c.kind='http_body' AND c.completeness='complete' AND f.status_code=200
                  AND f.outcome='response' AND c.etag IS NOT NULL
                ORDER BY old.run_order DESC,c.captured_at DESC LIMIT 1""",
                (self.rid,self.resource,self.variant)).fetchone()
        if not row:
            return None
        body = bytes(row['stored_bytes'])
        if sha256(body).hexdigest() != row['sha256']:
            raise http.CaptureError('stored_payload_digest_mismatch')
        return Prior(row['capture'],json.loads(row['capture_metadata']),body)

    def _running(self, conn, *, before_dispatch=True):
        self.collector._actor(conn)
        src, row = self.collector._lock(conn, self.run.source_id, self.run.id)
        if row['status'] != 'running' or not enabled(row['details']) or (before_dispatch and src['status'] != 'monitored'):
            raise http.CaptureError('acquisition_no_longer_running')
        if before_dispatch and http.scope(src,row['request_version']) != http.scope(self.run.metadata['source'],self.run.request_version):
            raise http.CaptureError('acquisition_scope_changed')

    def reserve(self, headers):
        # A committed reservation counts against the cap even if dispatch outcome
        # is unknown after a crash. Never retry this write with a fresh UUID.
        attempt = str(uuid4())
        with self.collector._connection() as conn, conn.transaction():
            self._running(conn)
            counts = conn.execute("""SELECT count(*) AS n,coalesce(sum(bytes_received),0) AS bytes
                   FROM jobwatch.fetch_attempts WHERE run=%s""", (self.rid,)).fetchone()
            if counts['n'] != self.count or counts['n'] >= http.REQUEST_LIMIT or counts['bytes'] >= http.BYTE_LIMIT:
                raise http.CaptureError('reservation_budget_exhausted')
            conn.execute("INSERT INTO jobwatch.resources(resource_id,uri,resource_kind) VALUES (%s,%s,'ats_json') "
                         "ON CONFLICT(resource_id) DO NOTHING",(self.resource,self.uri))
            resource = conn.execute('SELECT uri FROM jobwatch.resources WHERE resource_id=%s',(self.resource,)).fetchone()
            if resource['uri'] != self.uri:
                raise http.CaptureError('resource_identity_mismatch')
            conn.execute("""INSERT INTO jobwatch.fetch_attempts
                (fetch_attempt_id,run,resource,purpose,method,requested_uri,variant_key,
                 request_metadata,outcome,reserved_at)
                VALUES (%s,%s,%s,'enumerate','GET',%s,%s,%s,'reserved',clock_timestamp())""",
                (attempt,self.rid,self.resource,self.uri,self.variant,http.canonical(headers)))
        self.count += 1
        return attempt

    def record(self, attempt, response, prior):
        """Store bytes/metadata before parser or publisher can see them."""
        capture = None
        with self.collector._connection() as conn, conn.transaction():
            self._running(conn, before_dispatch=False)
            at = _now(conn)
            revalidated = prior.capture if prior else None
            # An invalid 304 is a receipt without usable representation.
            if response.status != 304 and response.body is not None:
                body = response.body
                digest = sha256(body).hexdigest()
                conn.execute("INSERT INTO jobwatch.payloads(sha256,byte_length,stored_bytes) VALUES (%s,%s,%s) "
                             "ON CONFLICT(sha256) DO NOTHING",(digest,len(body),body))
                actual = conn.execute('SELECT stored_bytes FROM jobwatch.payloads WHERE sha256=%s',(digest,)).fetchone()
                if bytes(actual['stored_bytes']) != body:
                    raise http.CaptureError('payload_collision')
                capture = http.key('http-capture',attempt)
                typ = _header(response.metadata,'content-type')
                # The raw content-type header is retained even when charset parsing
                # is unsupported; do not guess a charset.
                media = typ.split(';')[0].strip().lower() if typ else None
                conn.execute("""INSERT INTO jobwatch.captured_representations
                    (captured_representation_id,run,resource,origin_attempt,payload,kind,completeness,
                     media_type,content_encoding,variant_key,etag,last_modified,capture_metadata,captured_at,recorded_at)
                    VALUES (%s,%s,%s,%s,%s,'http_body',%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (capture,self.rid,self.resource,attempt,digest,'complete' if response.complete else 'partial',
                     media,_header(response.metadata,'content-encoding'),self.variant,_header(response.metadata,'etag'),
                     _header(response.metadata,'last-modified'),http.canonical(response.metadata),at,at))
            outcome = ('response' if response.complete and response.status is not None else
                       'transport_failure' if response.reason=='transport_failure' else 'aborted')
            # Dispatched_at is the committed reservation time (a conservative
            # lower bound); record only after an actual dispatch returns.
            changed = conn.execute("""UPDATE jobwatch.fetch_attempts SET outcome=%s,status_code=%s,
                  bytes_received=%s,final_uri=%s,response_metadata=%s,dispatched_at=reserved_at,finished_at=%s,result_recorded_at=%s,
                  failure_reason=%s,revalidated_representation=%s
                WHERE fetch_attempt_id=%s AND run=%s AND outcome='reserved'""",
                (outcome,response.status,response.nbytes,self.uri if response.status else None,
                 http.canonical(response.metadata),at,at,
                 response.reason or ('unresolved_304' if response.status==304 and not prior else None),
                 revalidated,attempt,self.rid)).rowcount
            if changed != 1:
                raise http.CaptureError('attempt_already_recorded')
        self.receipt = Receipt(attempt, revalidated or capture, at)
        return self.receipt


def collect(collector, run, *, transport=None):
    store = Store(collector,run)
    def get(uri):
        if uri != store.uri or store.count:
            raise http.CaptureError('invalid_acquisition_request')
        return http.acquire(store,uri,transport=transport)[0]
    observation = fetch(run,collector.processing,get_json=get,clock=lambda: store.receipt.at)
    receipt = store.receipt
    if not receipt or not receipt.capture:
        raise http.CaptureError('missing_capture_receipt')
    return replace(observation,request_count=store.count,coverage={**observation.coverage,
                   MARKER:{'attempt':receipt.attempt,'capture':receipt.capture,'policy':http.POLICY}})


def comparable(source, previous, run):
    """Do not infer a negative across contract, region, or endpoint changes."""
    wanted = http.scope(run.metadata['source'],run.request_version)
    if http.scope(source,run.request_version) != wanted:
        return False
    if previous is None:
        return True
    try:
        return http.scope(previous['details']['source'],previous['request_version']) == wanted
    except (KeyError, http.CaptureError):
        # Imported/old registrations need not include a comparable source scope.
        return False


def finish(conn, rid, status, observation=None):
    """Called in the same transaction as the legacy terminal receipt.
    
    Source and collection run are already locked by the publisher. No network.
    """
    from .publisher import CollectionError
    old = conn.execute('SELECT * FROM jobwatch.collection_runs WHERE id=%s',(rid,)).fetchone()
    if not enabled(old['details']):
        return
    run = conn.execute('SELECT * FROM jobwatch.acquisition_runs WHERE acquisition_run_id=%s',(str(rid),)).fetchone()
    if not run or run['status']!='running' or run['publication_status']!='pending':
        raise CollectionError('Missing pending acquisition registration',rid)
    attempts = conn.execute("""SELECT f.*,c.captured_representation_id AS capture,c.completeness,
        c.resource AS capture_resource,c.variant_key AS capture_variant
        FROM jobwatch.fetch_attempts f LEFT JOIN jobwatch.captured_representations c
        ON c.origin_attempt=f.fetch_attempt_id WHERE f.run=%s ORDER BY f.reserved_at,f.fetch_attempt_id""",
        (str(rid),)).fetchall()
    valid = observation is not None
    final_capture = None
    if valid:
        marker = observation.coverage.get(MARKER) or {}
        if (marker.get('policy')!=http.POLICY or len(attempts)!=observation.request_count
                or not attempts or len(attempts)>http.REQUEST_LIMIT):
            raise CollectionError('Acquisition receipt count mismatch',rid)
        last=attempts[-1]
        final_capture=last['revalidated_representation'] or last['capture']
        if (last['fetch_attempt_id']!=marker.get('attempt') or final_capture!=marker.get('capture')
                or not final_capture or last['outcome']!='response'
                or last['status_code'] not in (200,304)
                or last['finished_at']!=observation.fetched_at):
            raise CollectionError('Acquisition receipt mismatch',rid)
        if last['status_code']==200 and last['completeness']!='complete':
            raise CollectionError('Incomplete acquisition receipt',rid)
        if last['status_code']==304:
            prior = conn.execute("""SELECT c.resource,c.variant_key,c.completeness,c.captured_at,c.etag,f.status_code
                FROM jobwatch.captured_representations c JOIN jobwatch.fetch_attempts f ON f.fetch_attempt_id=c.origin_attempt
                WHERE c.captured_representation_id=%s""",(final_capture,)).fetchone()
            if (not prior or prior['resource']!=last['resource'] or prior['variant_key']!=last['variant_key']
                or prior['completeness']!='complete' or prior['status_code']!=200 or not prior['etag']
                or prior['captured_at']>=last['reserved_at']):
                raise CollectionError('Invalid revalidation reference',rid)
    pub = {'published':'published','failed':'failed','superseded':'superseded','skipped':'not_published'}[status]
    run_state = 'failed' if status=='failed' else 'cancelled' if status=='skipped' and not attempts else 'completed'
    at = _now(conn)
    conn.execute("""UPDATE jobwatch.acquisition_runs SET status=%s,publication_status=%s,
         finished_at=%s,result_recorded_at=%s,termination_reason=%s WHERE acquisition_run_id=%s""",
         (run_state,pub,old['finished_at'],at,status,str(rid)))
    validity = ('valid' if valid else 'partial' if any(a['completeness']=='partial' for a in attempts)
                else 'invalid' if any(a['capture'] for a in attempts)
                else 'unavailable' if attempts else 'not_checked')
    enumeration = ('complete_under_contract' if valid and observation.absence_safe
                  else 'unverified' if valid else 'incomplete')
    absence = bool(status=='published' and valid and old['absence_safe'])
    coverage = http.key('coverage',str(rid))
    conn.execute("""INSERT INTO jobwatch.coverage_assessments
        (coverage_assessment_id,run,source,scope_key,scope_definition,contract_revision,
         capture_validity,enumeration,absence_safe,expected_members,enumerated_members,captured_members,
         valid_members,skipped_members,basis,provider_details,assessed_at,recorded_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (coverage,str(rid),old['source_id'],run['scope_key'],run['scope_definition'],old['request_version'],
         validity,enumeration,absence,observation.source_records if valid and observation.absence_safe else None,
         observation.source_records if valid else None,observation.source_records if valid else None,
         len(observation.records) if valid else None,observation.skipped if valid else None,
         'existing_provider_validation' if valid else 'no_validated_enumeration',
         http.canonical({'attempts':len(attempts),'terminal_status':status,
                         'absence_suppressed_for_scope':bool(status=='published' and valid and observation.absence_safe and not absence)}),at,at))
    for attempt in attempts:
        conn.execute("INSERT INTO jobwatch.coverage_evidence_attempts VALUES (%s,%s)",(coverage,attempt['fetch_attempt_id']))
    captures={a['capture'] for a in attempts if a['capture']}
    captures.update(a['revalidated_representation'] for a in attempts if a['revalidated_representation'])
    for capture in sorted(captures):
        conn.execute("INSERT INTO jobwatch.coverage_evidence_captures VALUES (%s,%s)",(coverage,capture))
    if status=='superseded':
        return  # actual receipts retained; no authoritative listing observation
    if status=='published' and not valid:
        raise CollectionError('Published without validated acquisition',rid)
    rows=conn.execute("""SELECT p.posting_key,p.current_version_id,p.last_seen_run_id,v.evidence_sha256
         FROM jobwatch.postings p JOIN jobwatch.posting_versions v ON v.id=p.current_version_id
         WHERE p.source_id=%s ORDER BY p.posting_key""",(old['source_id'],)).fetchall()
    records={r.key:r for r in observation.records} if valid else {}
    seen=set()
    for row in rows:
        key=row['posting_key']
        visible=status=='published' and row['last_seen_run_id']==rid
        if visible:
            if key not in records or sha256(records[key].evidence).hexdigest()!=row['evidence_sha256']:
                raise CollectionError('Acquisition member/version mismatch',rid)
            seen.add(key)
            outcome,version='seen',row['current_version_id']
            # Link the original retained parsed record without copying its bytes.
            document=http.key('retained-posting-version',str(version))
            conn.execute("""INSERT INTO jobwatch.document_versions
                (document_version_id,content_digest,representation,retained_posting_version_id)
                VALUES (%s,%s,'retained_parsed_provider_record',%s)
                ON CONFLICT(retained_posting_version_id) DO NOTHING""",(document,row['evidence_sha256'],version))
            doc=conn.execute("""SELECT document_version_id,content_digest FROM jobwatch.document_versions
                    WHERE retained_posting_version_id=%s""",(version,)).fetchone()
            if doc['content_digest']!=row['evidence_sha256']:
                raise CollectionError('Retained document digest mismatch',rid)
            conn.execute("INSERT INTO jobwatch.listing_version_documents VALUES (%s,%s) ON CONFLICT DO NOTHING",
                         (version,doc['document_version_id']))
        else:
            outcome,version=('absent_in_scope' if absence else 'unchecked' if status=='skipped' and not attempts
                             else 'inadequate_coverage'),None
        conn.execute("""INSERT INTO jobwatch.listing_observations
             (observation_id,listing,source_id,window_ref,run_ref,outcome,coverage_ref,seen_version,observed_at,recorded_at)
             VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
             (http.key('listing-observation',str(rid),key),key,old['source_id'],str(rid),str(rid),
              outcome,coverage,version,observation.fetched_at if valid else None,at))
    if status=='published' and seen!=set(records):
        raise CollectionError('Acquisition membership accounting mismatch',rid)
