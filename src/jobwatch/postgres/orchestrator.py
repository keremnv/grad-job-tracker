"""Sequential monitored-source collection. Each Stage 2 publication owns its transaction."""
from collections import Counter
from datetime import datetime,timezone
import time

from jobwatch import feeds
from jobwatch.render import text
from .collection import iso
from .failures import host, host_refused, provider_refused
from .publisher import Collector,CollectionError


WORKDAY_GAP_S = 20.0  # between Workday boards, which may share one request limit


def failed_days(conn, source_ids):
    """UTC days with a failed scheduled collection since each board's last success. Validation runs do not count."""
    rows = conn.execute("""SELECT r.source_id, count(DISTINCT (r.started_at AT TIME ZONE 'UTC')::date) AS days
        FROM jobwatch.collection_runs r WHERE r.source_id = ANY(%s) AND r.mode='publish' AND r.status='failed'
        AND r.run_order > coalesce((SELECT max(p.run_order) FROM jobwatch.collection_runs p
            WHERE p.source_id=r.source_id AND p.mode='publish' AND p.status='published'), 0)
        GROUP BY r.source_id""", (list(source_ids),)).fetchall()
    return {r['source_id']: r['days'] for r in rows}


def alert_due(days):
    """Third failed day, then a weekly reminder. A daily alert for one known board would hide a new problem."""
    return days % 7 == 3


def collect_monitored(collector, *, get_json=None, pause=None, max_sources=1000,
                      capture_greenhouse=None, capture_transport=None):
    """Replace one monitored Greenhouse request with captured acquisition, never a second poll."""
    if type(max_sources) is not int or not 1<=max_sources<=10000:
        raise ValueError('Source bound must be 1..10000')
    started=iso(datetime.now(timezone.utc))
    with collector._connection() as conn:
        sources=conn.execute("SELECT id,provider,board,region FROM jobwatch.sources WHERE status='monitored' ORDER BY id LIMIT %s",(max_sources+1,)).fetchall()
    if len(sources)>max_sources:
        raise ValueError('Monitored source bound exceeded; no collection started')
    if capture_greenhouse is not None:
        if type(capture_greenhouse) is not int or not any(
                s['id'] == capture_greenhouse and s['provider'] == 'greenhouse' for s in sources):
            raise ValueError('Capture requires one monitored Greenhouse source')
        if get_json is not None:
            raise ValueError('JSON fixtures cannot provide HTTP capture evidence')
        import httpx  # Preflight the optional dependency before any dispatch.
        if capture_transport is not None and not isinstance(capture_transport, httpx.BaseTransport):
            raise ValueError('Expected an HTTPX transport')
    outcomes=[]
    refused=set()  # hosts, and whole providers, that refused, limited or challenged us in this scan
    sources.sort(key=lambda s:s['provider']=='workday')  # the slow boards last, so they delay nothing else
    workday_asked=False
    for source in sources:
        run_id=None
        error=None
        captured = source['id'] == capture_greenhouse
        attempts = 0

        def count_request(request):
            def dispatch(*args, **kwargs):
                nonlocal attempts
                attempts += 1
                return request(*args, **kwargs)
            return dispatch

        address = None
        try:
            address = host(source)
            if address in refused or source['provider'] in refused:
                run_id, status = collector.record_not_asked(source['id'])
                error = {'code': 'not_asked', 'sqlstate': None, 'reason': 'not_asked'}
            elif captured:
                run_id, status = collector.collect_source_captured(source['id'], transport=capture_transport)
            else:
                kwargs = {'get_json': count_request(get_json or feeds.request_json),
                          'get_text': count_request(feeds.request_text)}
                if pause is not None:
                    kwargs['pause'] = pause
                if source['provider'] == 'workday':
                    if workday_asked:
                        (pause or time.sleep)(WORKDAY_GAP_S)
                    workday_asked = True
                run_id, status = collector.collect_source(source['id'], **kwargs)
        except CollectionError as exc:
            run_id,status=exc.run_id,exc.outcome
            error={'code':'collection_or_publication_failed','sqlstate':exc.sqlstate,'reason':exc.reason}
            if address and host_refused(source['provider'], exc.reason):
                refused.add(address)
            if provider_refused(source['provider'], exc.reason):
                refused.add(source['provider'])
        except Exception:
            status='unknown';error={'code':'unexpected_source_error'}
        row={'request_attempts': None if captured else attempts, 'source_id':source['id'],'source':source['provider']+':'+source['board'],
             'run_id':str(run_id) if run_id else None,'status':status,'error':error}
        try:
            with collector._connection() as conn:
                run=conn.execute('SELECT status,source_id,fetched_at,finished_at,source_records,vacancies,skipped_non_vacancies,absence_safe '
                    'FROM jobwatch.collection_runs WHERE id=%s',(run_id,)).fetchone() if run_id else None
                if captured and run:
                    receipt = conn.execute("""SELECT count(*) AS attempts, coalesce(sum(bytes_received), 0) AS bytes
                        FROM jobwatch.fetch_attempts WHERE run=%s""", (str(run_id),)).fetchone()
                    row.update(request_attempts=receipt['attempts'], captured_bytes=int(receipt['bytes']))
            if run and run['source_id']==source['id']:
                row.update({k:v for k,v in run.items() if k!='source_id'})
            elif status not in ('unknown','running'):
                row['status']='unknown';row['error']={'code':'run_outcome_unconfirmed'}
        except Exception:
            # Prior committed sources remain valid; no speculative success after lost connectivity.
            row['status']='unknown';row['error']={'code':'run_outcome_unconfirmed'}
        if row['status']=='running':row['status']='unknown'
        if row['status']=='published' and row['error'] is not None:
            row['error']=None;row['recovered_after_uncertainty']=True
        row['coverage']='absence_safe' if row['status']=='published' and row.get('absence_safe') else 'positive_only' if row['status']=='published' else 'no_publication'
        outcomes.append(row)
    counts=dict(Counter(r['status'] for r in outcomes))
    published=counts.get('published',0)
    # A nonzero exit code emails the owner. One bad day for one board is only logged.
    unpublished=[r for r in outcomes if r['status']!='published']
    if counts.get('unknown') or (counts.get('failed') and not published):code=2
    elif not sources or 2*len(unpublished)>=len(outcomes):code=1
    elif unpublished:
        try:
            with collector._connection() as conn:days=failed_days(conn,[r['source_id'] for r in unpublished])
            for row in unpublished:row['failed_days']=days.get(row['source_id'],0)
            code=int(any(alert_due(r['failed_days']) for r in unpublished))
        except Exception:code=1  # an unknown streak must not stay quiet
    else:code=0
    return {'schema':'jobwatch.postgres.scan/1','started_at':started,'finished_at':iso(datetime.now(timezone.utc)),
        'request_attempts': sum(r['request_attempts'] for r in outcomes)
            if all(r['request_attempts'] is not None for r in outcomes) else None,
        'selected_sources':len(sources),'counts':counts,'positive_only':sum(r['coverage']=='positive_only' for r in outcomes),
        'absence_safe':sum(r['coverage']=='absence_safe' for r in outcomes),'sources':outcomes,'exit_code':code,
        'failure_reasons':dict(Counter(_reason(r) or 'unknown' for r in outcomes if r['status'] in ('failed','unknown'))),
        'warning':'no_monitored_sources' if not sources else None,
        'note':'Per-source commits are independent. Nonzero exit does not undo successful publications.'}


def _reason(row):
    error=row.get('error')
    return error.get('reason') if isinstance(error,dict) else None


def actions_summary(result):
    lines=['# PostgreSQL collection summary','',
        f"Selected sources: {result['selected_sources']}; published: {result['counts'].get('published',0)}; absence-safe: {result['absence_safe']}; positive-only: {result['positive_only']}.",
        'No owner records are queried. not_seen is not verified closure.','',
        '| Source | Outcome | Reason | Validated vacancies | Coverage |','|---|---|---|---:|---|']
    for row in result['sources']:
        lines.append(f"| {text(row['source'])} | {text(row['status'])} | {text(_reason(row) or '')} | {text(row.get('vacancies') if row.get('vacancies') is not None else 'unknown')} | {text(row['coverage'])} |")
    if result['warning']:lines+=['',text(result['warning'])]
    return '\n'.join(lines)+'\n'
