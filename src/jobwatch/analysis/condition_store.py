"""Write supported condition candidates as typed claims. The full envelope, including abstentions, stays in the artifact.

This is the conditions node's own persistence. Changing it does not re-run other claim families.
"""
from .common import AnalysisError, digest


def publish(conn, meta, result, locate):
    ready = [(i, c) for i, c in enumerate(result['candidates']) if not c['review_reasons']]
    if not ready:
        return
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('gjw:m3:assertion-order',0))")
    order = conn.execute('SELECT coalesce(max(record_order),0) AS n FROM jobwatch.assertions').fetchone()['n']
    for n, (i, c) in enumerate(ready, 1):
        detail = c['detail']
        if c['type'] != 'ConditionClaim' or not {'statement', 'target'} <= {s['role'] for s in c['evidence']}:
            raise AnalysisError('missing_claim_support')
        aid = digest(['analysis-assertion', meta['id'], i])
        conn.execute("""INSERT INTO jobwatch.assertions(assertion_id,about,basis,produced_by,recorded_at,record_order,scope_text)
            VALUES (%s,%s,'system_interpretation',%s,clock_timestamp(),%s,%s)""",
                     (aid, meta['listing_version'], meta['id'], order + n, c['scope_text']))
        conn.execute("""INSERT INTO jobwatch.condition_claims(condition_claim_id,assertion,kind,modality,availability,condition_text,wording)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                     (aid, aid, detail['kind'], detail.get('modality'), detail.get('availability'), detail.get('condition_text'), detail['wording']))
        for lid in sorted({locate(s) for s in c['evidence']}):
            conn.execute('INSERT INTO jobwatch.assertion_support VALUES (%s,%s)', (aid, lid))
