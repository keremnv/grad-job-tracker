"""Bounded M6c crawler pilot on a disposable restore. Never a production target; nothing is activated or scheduled.

First run `rehearsal.py --work DIR restore BACKUP.dump MANIFEST.json`. Then, with --work DIR:

  replay CAPTURES...            offline: saved D1 pages, keyword scores, no network and no model
  preflight EMPLOYERS APPROVAL  live: robots.txt and first page only, no model
  crawl EMPLOYERS APPROVAL      live: the integrated crawler with Jev (OPENROUTER_API_KEY)
  verify EMPLOYERS APPROVAL     live: hand candidates to M6b and check each board against the employer's site
  report STAGE                  measures and evidence checks; prints counts and employer IDs only

EMPLOYERS: [{"id", "name", "seed", "hosts", "stratum", "known_boards"}]. APPROVAL is written only after the owner approves:
{"approved_by", "approved_on", "employers_sha256", "requests", "model_usd"}. Both limits cover all live stages together, and
each employer's worst case is set aside before it starts. The container has no network; only this process makes requests.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import statistics
import threading
import time
from urllib.parse import urlsplit

from rehearsal import connect, m5
from jobwatch.discovery.focused import Crawler, JevScorer, Plan, ats
from jobwatch.discovery.focused_http import ROBOTS_AGENT, PublicTransport, url_identity
from jobwatch.discovery.robots import Robots
from jobwatch.postgres.acquisition_http import Response, canonical
from jobwatch.postgres.employer_registration import latest_review, review_registration
from jobwatch.postgres.focused_discovery import Store, candidate_sources, register_crawl_candidate, run_focused
from jobwatch.postgres.source_registration import route_registration, verify_routed_board

MODEL, PRICE = 'typesafe/jev-1.16-20261216', 0.042  # list price per million input tokens, before any discount
ACTOR = 'operator:m6c-pilot:'
PREFLIGHT_REQUESTS, CRAWL_REQUESTS, VERIFY_REQUESTS, BOARDS_CHECKED = 4, 24, 8, 2
HTML = {'headers': [('content-type', 'text/html')], 'omitted_names': []}
UNCHANGED = ('sources', 'postings', 'posting_versions', 'posting_events', 'collection_runs')


class NoModel:
    """Preflight: stops the run after its first page without calling a model."""
    model = 'none'

    def score(self, page, links, depth):
        return {}, {'status': 'not_run'}


class Keywords:
    """Offline stand-in with the Jev client's interface, so replay builds the real questions and sizes."""
    model = 'keyword-stand-in'

    def evaluate(self, request):
        scores = {}
        for key, q in request['questions'].items():
            link = q['instructions']['link']
            text = (link['text'] + ' ' + urlsplit(link['url']).path).lower()
            early = bool(re.search(r'graduat|early.?career|intern|placement|apprentic|student', text))
            hub = bool(re.search(r'career|job|vacanc|join|work.with|opening|position|opportunit', text))
            scores[key] = .9 if early else .6 if hub and key.endswith('hub') else .3 if hub else .02
        return {'status': 'ok', 'scores': scores, 'bytes': len(canonical({k: request[k] for k in ('model', 'state', 'questions')})),
                'usage': {}, 'seconds': 0}


class Saved:
    """D1 captures as a transport. Robots rules were not saved, so replay cannot say anything about them."""

    def __init__(self, base, site):
        self.pages, self.missing = {}, 0
        for r in site['records']:
            if r['state'] == 'ok' and r.get('file') and (base / r['file']).is_file():
                self.pages[r['final']] = base / r['file']
                if r['url'] != r['final']:
                    self.pages.setdefault(r['url'], r['final'])

    def fetch(self, url, *, byte_limit, deadline):
        hit = self.pages.get(url)
        if url.endswith('/robots.txt'):
            return Response(200, {'headers': [('content-type', 'text/plain')], 'omitted_names': []}, b'User-agent: *\nDisallow:', True, None)
        if isinstance(hit, str):
            return Response(302, {**HTML, **({'redirect': u} if (u := url_identity(hit)) else {})}, b'', True, None)
        if hit is None:
            self.missing += 1
            return Response(404, HTML, b'', True, None)
        body = hit.read_bytes()
        return Response(200, HTML, body[:byte_limit], len(body) <= byte_limit, None if len(body) <= byte_limit else 'byte_limit', len(body))


class Budget:
    """Worst case set aside before work starts and settled afterwards; survives restarts through one append-only file."""

    def __init__(self, work, employers, approval):
        a = json.loads(approval.read_text())
        if not a['approved_by'] or a['employers_sha256'] != sha256(employers.read_bytes()).hexdigest():
            raise SystemExit('Approval missing, or given for a different employer list')
        self.limits = {'requests': a['requests'], 'usd': a['model_usd']}
        self.path, self.lock, self.used = work / 'pilot-budget.jsonl', threading.Lock(), Counter()
        for line in self.path.read_text().splitlines() if self.path.exists() else ():
            self.used.update({k: v for k, v in json.loads(line).items() if k in self.limits})

    def add(self, note, **amount):
        """Positive amounts reserve, negative ones return what was not used. False when the limit would be passed."""
        with self.lock:
            if any(v > 0 and self.used[k] + v > self.limits[k] for k, v in amount.items()):
                return False
            for k, v in amount.items():
                self.used[k] += v
            with self.path.open('a') as f:
                f.write(json.dumps({'note': note, **amount}) + '\n')
            return True


def employer_row(conn, e):
    """The disposable copy needs a reviewed careers address; an unknown employer is added there only."""
    slug = 'pilot-' + e['id'].lower()
    with conn.transaction():
        conn.execute("SELECT set_config('jobwatch.actor',%s,true)", (ACTOR + 'setup',))
        return conn.execute("""INSERT INTO jobwatch.employers(slug,name,careers_url) VALUES (%s,%s,%s)
            ON CONFLICT(slug) DO UPDATE SET careers_url=excluded.careers_url RETURNING id""", (slug, e['name'], e['seed'])).fetchone()['id']


def live(work, stage, employers, approval):
    budget, people = Budget(work, employers, approval), json.loads(employers.read_text())
    with connect(m5.config(work, 'jobwatch_owner')) as conn:
        ids = {e['id']: employer_row(conn, e) for e in people}
        # by name and first page, so a corrected address gets its own preflight
        past = conn.execute("""SELECT p.request_limit cap,p.scope_definition::jsonb->>'employer_name' name,p.scope_definition::jsonb->>'seed' seed,
            EXISTS(SELECT 1 FROM jobwatch.captured_representations c JOIN jobwatch.document_versions d ON d.origin_capture=c.captured_representation_id
                   WHERE c.run=r.acquisition_run_id) readable
            FROM jobwatch.acquisition_runs r JOIN jobwatch.acquisition_plans p ON p.acquisition_plan_id=r.plan""").fetchall()
    done = {(r['name'], r['seed']) for r in past if r['cap'] == (PREFLIGHT_REQUESTS if stage == 'preflight' else CRAWL_REQUESTS)}
    readable = {(r['name'], r['seed']) for r in past if r['cap'] == PREFLIGHT_REQUESTS and r['readable']}

    def one(e):
        cap = PREFLIGHT_REQUESTS if stage == 'preflight' else CRAWL_REQUESTS
        plan = Plan(ids[e['id']], e['seed'], tuple(e['hosts']), request_limit=cap)
        usd = 0 if stage == 'preflight' else plan.decision_budget_usd
        if (e['name'], e['seed']) in done:
            return e['id'], 'already run'   # never repeated automatically
        if stage == 'crawl' and (e['name'], e['seed']) not in readable:
            return e['id'], 'not started: preflight could not read the first page'   # a refusal is not asked twice
        if not budget.add(f'{stage} {e["id"]}', requests=cap, usd=usd):
            return e['id'], 'not started: approved budget would be exceeded'
        with connect(m5.config(work, 'jobwatch_collector')) as conn:
            if stage == 'preflight':
                r = Crawler(plan, Store(conn, actor=ACTOR + stage), PublicTransport(), NoModel()).run()
                spent = 0
            else:
                from jobwatch.resolution.jev import JevClient
                client = JevClient(api_key=os.environ['OPENROUTER_API_KEY'], base_url='https://openrouter.ai/api', model=MODEL,
                                   max_calls=plan.model_calls, usd_limit=plan.decision_budget_usd, usd_per_million=PRICE,
                                   ledger_path=work / f'jev-{e["id"]}.jsonl')
                try:
                    r = run_focused(conn, plan, client, actor=ACTOR + stage)
                finally:
                    client.close()
                spent = client.reserved_usd
        budget.add(f'{stage} {e["id"]} unused', requests=r['requests'] - cap, usd=spent - usd)
        return e['id'], r['reason']
    if stage == 'verify':
        return verify(work, people, ids, budget)
    with ThreadPoolExecutor(8) as pool:   # different employers, so never two workers on one host
        for ident, result in pool.map(one, people):
            print(ident, result, flush=True)


GUARD, HOSTS = threading.Lock(), {}


class Checked:
    """get_bytes for the existing board checker: pinned transport, robots rules and a hard request limit."""

    def __init__(self, limit, transport=None, pause=time.sleep):
        self.limit, self.transport, self.pause = limit, transport or PublicTransport(), pause
        self.requests, self.robots, self.log = 0, {}, []

    def one(self, url, max_bytes):
        if self.requests >= self.limit:
            return None
        self.requests += 1
        host = urlsplit(url).hostname
        with GUARD:
            lock = HOSTS.setdefault(host, threading.Lock())
        with lock:   # shared by all workers: job-board hosts serve many employers
            return self.send(url, max_bytes)

    def send(self, url, max_bytes):
        self.pause(1)
        r = self.transport.fetch(url, byte_limit=max_bytes, deadline=time.monotonic() + 20)
        self.log.append((urlsplit(url).hostname, r.status, r.reason))
        return r

    def __call__(self, url, *, max_bytes=2 * 1024 * 1024, **_):
        for _ in range(3):
            url = url_identity(url)
            if not url:
                break
            u = urlsplit(url)
            if u.hostname not in self.robots:
                r = self.one(f'https://{u.hostname}/robots.txt', 512 * 1024)
                to = r.metadata.get('redirect') if r and r.status in (301, 302, 307, 308) else None
                if to and to in (f'https://www.{u.hostname}/robots.txt', f'https://{u.hostname.removeprefix("www.")}/robots.txt'):
                    r = self.one(to, 512 * 1024)
                text = '' if r and r.status in (404, 410) else r.body.decode('utf-8-sig', 'replace') if r and r.status == 200 and r.complete else None
                self.robots[u.hostname] = None if text is None else Robots(text, ROBOTS_AGENT)
            rules = self.robots[u.hostname]
            if rules is None or not rules.allowed(u.path + ('?' + u.query if u.query else '')):
                self.log.append((u.hostname, None, 'robots'))
                break
            r = self.one(url, max_bytes)
            if r is None or r.status is None:
                break
            if r.status in (301, 302, 303, 307, 308):
                url = r.metadata.get('redirect')
                continue
            return r.status, r.body or b'', url
        return 0, b'', url or ''


def verify(work, people, ids, budget, get=Checked):
    """Fixture review in the disposable copy, M6b routing, then the existing two-way website check."""
    def one(e):
        out = []
        with connect(m5.config(work, 'jobwatch_collector')) as conn:
            run = conn.execute("""SELECT r.acquisition_run_id id FROM jobwatch.acquisition_runs r JOIN jobwatch.acquisition_plans p
                ON p.acquisition_plan_id=r.plan WHERE p.employer=%s AND p.request_limit=%s AND r.status='completed'""",
                               (ids[e['id']], CRAWL_REQUESTS)).fetchone()
            first = {}
            for c in candidate_sources(conn, run['id']) if run else ():
                if c['board_address']:
                    first.setdefault(ats(c['uri']).key, c)
            for key, c in sorted(first.items())[:BOARDS_CHECKED]:
                rid, _ = register_crawl_candidate(conn, c['discovery_outcome_id'], actor=ACTOR + 'verify')
                before = route_registration(conn, rid)['status']
                with connect(m5.config(work, 'jobwatch_owner')) as owner:
                    if not latest_review(owner, rid):
                        review_registration(owner, rid, employer_id=ids[e['id']], status='accepted', reason='Pilot fixture, not an owner decision',
                                            actor=ACTOR + 'fixture', expected_review_id=None)
                row = {'id': e['id'], 'board': key, 'before_review': before, 'routing': route_registration(conn, rid)['status']}
                if row['routing'] in ('routed', 'reused') and budget.add(f'verify {e["id"]}', requests=VERIFY_REQUESTS):
                    fetch = get(VERIFY_REQUESTS)
                    try:
                        row['identity'] = verify_routed_board(conn, key, get_bytes=fetch).status
                    except Exception as exc:
                        row['identity'] = type(exc).__name__
                    budget.add(f'verify {e["id"]} unused', requests=fetch.requests - VERIFY_REQUESTS)
                    row.update(requests=fetch.requests, log=fetch.log)
                out.append(row)
        return out
    with ThreadPoolExecutor(8) as pool:   # one worker per employer
        out = [r for rows in pool.map(one, people) for r in rows]
    if out:
        (work / 'pilot-verify.json').write_text(json.dumps(out, indent=1))
    print(json.dumps({k: dict(Counter(r.get(k) for r in out)) for k in ('before_review', 'routing', 'identity')}))


def replay(work, folders):
    people = []
    clock = threading.local()
    sites = {}
    for folder in folders:
        for f in sorted(folder.glob('*/site.json')):
            site = json.loads(f.read_text())
            sites.setdefault(site['group'], (folder.parent, site))
    with connect(m5.config(work, 'jobwatch_owner')) as conn:
        for n, (group, (base, site)) in enumerate(sorted(sites.items()), 1):
            root = url_identity(site['root'])
            hosts = [urlsplit(root).hostname] + [h for h in site['hosts'] if not re.search('greenhouse|ashby|lever', h)]
            e = {'id': f'R{n:02}', 'name': 'Replay ' + group, 'seed': root, 'hosts': list(dict.fromkeys(hosts))[:4]}
            people.append((e, employer_row(conn, e), base, site))

    def one(item):
        e, ident, base, site = item
        clock.now = 0.0

        def sleep(s):
            clock.now += s
        saved = Saved(base, site)
        with connect(m5.config(work, 'jobwatch_collector')) as conn:
            store = Store(conn, actor=ACTOR + 'replay')
            r = Crawler(Plan(ident, e['seed'], tuple(e['hosts'])), store, saved, JevScorer(Keywords()), clock=lambda: clock.now, sleep=sleep).run()
        known = {a.key for p in site['records'] for u in (p['url'], p['final']) if (a := ats(u))}
        return {'id': e['id'], **r, 'not_captured': saved.missing, 'boards_in_d1_capture': sorted(known)}
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(one, people))
    (work / 'pilot-replay.json').write_text(json.dumps(rows, indent=1))
    print(len(rows), 'employers replayed;', sum(r['not_captured'] for r in rows), 'requests for pages D1 never saved')


def evidence_checks(conn, run):
    """Each check recomputes from stored rows; the result counts violations, so all must be zero."""
    q = lambda sql, *a: conn.execute(sql, a or (run,)).fetchall()
    bad = Counter()
    attempts = q("""SELECT f.*,c.payload,c.completeness,c.captured_representation_id cap,p.stored_bytes,p.byte_length FROM jobwatch.fetch_attempts f
        LEFT JOIN jobwatch.captured_representations c ON c.origin_attempt=f.fetch_attempt_id
        LEFT JOIN jobwatch.payloads p ON p.sha256=c.payload WHERE f.run=%s ORDER BY f.reserved_at""")
    plan = json.loads(q("SELECT scope_definition d FROM jobwatch.acquisition_runs WHERE acquisition_run_id=%s")[0]['d'])
    rules, last = {}, {}
    for a in attempts:
        u = urlsplit(a['requested_uri'])
        body = bytes(a['stored_bytes']) if a['stored_bytes'] is not None else None
        bad['attempt without result'] += a['outcome'] == 'reserved'
        bad['response without capture'] += a['status_code'] is not None and body is None
        bad['payload digest'] += body is not None and sha256(body).hexdigest() != a['payload']
        bad['host outside plan'] += u.hostname not in plan['hosts']
        if u.hostname in last:
            bad['requests too close'] += (a['reserved_at'] - last[u.hostname]).total_seconds() < plan['delay_seconds'] - .05
        last[u.hostname] = a['finished_at'] or a['reserved_at']
        if a['purpose'] == 'robots':
            if a['parent_attempt']:   # a followed robots.txt redirect also governs the host that sent it
                u = urlsplit(next(x['requested_uri'] for x in attempts if x['fetch_attempt_id'] == a['parent_attempt']))
            rules[u.hostname] = Robots(body.decode('utf-8-sig'), ROBOTS_AGENT) if a['status_code'] == 200 and a['completeness'] == 'complete' else (
                Robots('', ROBOTS_AGENT) if a['status_code'] in (404, 410) else None)
        else:
            r = rules.get(u.hostname)
            bad['page not allowed by stored robots file'] += r is None or not r.allowed(u.path + ('?' + u.query if u.query else ''))
    bad['over request limit'] += len(attempts) > plan['request_limit']
    for r in q("""SELECT l.*,p.stored_bytes,p.sha256 sha FROM jobwatch.evidence_locators l JOIN jobwatch.document_versions d ON d.document_version_id=l.document
            JOIN jobwatch.captured_representations c ON c.captured_representation_id=d.origin_capture JOIN jobwatch.payloads p ON p.sha256=d.payload WHERE c.run=%s"""):
        text = decoded(r['sha'], r['stored_bytes'])
        bad['quote differs from page'] += text[r['start_offset']:r['end_offset']] != r['exact_quote']
    selected = q("""SELECT d.*,r.uri,b.outcome batch,b.policy_parameters scored,b.eligible_candidates_ref links FROM jobwatch.acquisition_decisions d
        LEFT JOIN jobwatch.link_occurrences l ON l.link_occurrence_id=d.chosen_link LEFT JOIN jobwatch.resources r ON r.resource_id=l.destination
        LEFT JOIN jobwatch.acquisition_decisions b ON b.acquisition_decision_id=d.policy_parameters::jsonb->>'batch'
        WHERE d.within_run=%s AND d.outcome='selected'""")
    for d in selected:
        bad['choice without scored batch'] += (d['batch'] != 'deferred' or d['chosen_link'] not in json.loads(d['links'])
                                               or json.loads(d['scored'])['receipt']['status'] != 'ok')
    chosen = {d['acquisition_decision_id']: d['uri'] for d in selected}
    pages = [a for a in attempts if a['purpose'] == 'page']
    bad['page without its choice'] += sum(a['decision'] is None or chosen.get(a['decision']) != a['requested_uri'] for a in pages[1:])
    bad['redirect without parent'] += sum(a['purpose'] == 'redirect' and a['parent_attempt'] is None for a in attempts)
    bad['candidate without one support'] += len(q("""SELECT 1 x FROM jobwatch.discovery_outcomes o LEFT JOIN jobwatch.discovery_outcome_support s
        USING(discovery_outcome_id) WHERE o.run=%s GROUP BY o.discovery_outcome_id HAVING count(s.support_evidence_locator_id)<>1"""))
    bad['coverage incomplete or absence claimed'] += len(q("""SELECT 1 x FROM jobwatch.acquisition_runs r LEFT JOIN jobwatch.coverage_assessments c ON c.run=r.acquisition_run_id
        WHERE r.acquisition_run_id=%s AND (c.run IS NULL OR c.absence_safe OR c.enumeration<>'not_applicable' OR r.publication_status<>'not_published'
          OR (SELECT count(*) FROM jobwatch.coverage_evidence_attempts e WHERE e.coverage_assessment_id=c.coverage_assessment_id)
             <> (SELECT count(*) FROM jobwatch.fetch_attempts f WHERE f.run=r.acquisition_run_id))"""))
    return attempts, bad


_texts = {}


def decoded(sha, body):
    if sha not in _texts:
        _texts.clear()
        _texts[sha] = bytes(body).decode('utf-8-sig')
    return _texts[sha]


def report(work, stage):
    from datetime import datetime
    people, total, bad, per = {}, Counter(), Counter(), []
    if (work / 'pilot-employers.json').exists():
        people = {e['name']: e for e in json.loads((work / 'pilot-employers.json').read_text())}
    latency, model_s, fail, reasons = [], [], Counter(), Counter()
    replayed = {r['id']: r for r in json.loads((work / 'pilot-replay.json').read_text())} if stage == 'replay' else {}
    with connect(m5.config(work, 'jobwatch_migrator')) as conn:
        runs = conn.execute("""SELECT r.acquisition_run_id id,r.termination_reason why,r.started_at,r.finished_at,e.name,e.slug FROM jobwatch.acquisition_runs r
            JOIN jobwatch.acquisition_plans p ON p.acquisition_plan_id=r.plan JOIN jobwatch.employers e ON e.id=p.employer
            WHERE p.request_limit=%s AND (p.scope_definition::jsonb->>'employer_name' LIKE 'Replay %%')=%s ORDER BY e.slug""",
                            (PREFLIGHT_REQUESTS if stage == 'preflight' else CRAWL_REQUESTS, stage == 'replay')).fetchall()
        for r in runs:
            if people and r['name'] not in people:
                continue   # another pilot in the same disposable database
            attempts, b = evidence_checks(conn, r['id'])
            bad.update(b)
            e, ident = people.get(r['name'], {}), r['slug'].removeprefix('pilot-').upper()
            boards = sorted({ats(c['uri']).key for c in candidate_sources(conn, r['id']) if c['board_address']})
            native = conn.execute("SELECT count(DISTINCT resource) n FROM jobwatch.discovery_outcomes o JOIN jobwatch.discovery_outcome_support s USING(discovery_outcome_id) "
                                  "JOIN jobwatch.evidence_locators l ON l.evidence_locator_id=s.support_evidence_locator_id WHERE run=%s AND path_scheme='html_jsonld_script'",
                                  (r['id'],)).fetchone()['n']
            receipts = [json.loads(x['p'])['receipt'] for x in conn.execute("SELECT policy_parameters p FROM jobwatch.acquisition_decisions WHERE within_run=%s "
                                                                            "AND outcome='deferred'", (r['id'],))]
            parsed = conn.execute("SELECT count(*) n FROM jobwatch.document_versions d JOIN jobwatch.captured_representations c ON c.captured_representation_id=d.origin_capture "
                                  "WHERE c.run=%s", (r['id'],)).fetchone()['n']
            pages = [a for a in attempts if a['purpose'] != 'robots']
            for a in attempts:
                if a['finished_at']:
                    latency.append((a['finished_at'] - a['reserved_at']).total_seconds())
                kind = a['failure_reason'] or ('ok' if a['status_code'] == 200 else f'http {a["status_code"]}')
                fail[('robots: ' if a['purpose'] == 'robots' else 'page: ') + kind] += 1
                to = json.loads(a['response_metadata']).get('redirect') if isinstance(a['response_metadata'], str) else (a['response_metadata'] or {}).get('redirect')
                total['redirects from a page to a job board, not recorded as candidates'] += bool(to and ats(to))
            model_s += [x['seconds'] for x in receipts if x.get('seconds')]
            known = set(e.get('known_boards') or replayed.get(ident, {}).get('boards_in_d1_capture') or ())
            total.update(requests=len(attempts), pages=len(pages), parsed_pages=parsed, received_bytes=sum(a['bytes_received'] or 0 for a in attempts),
                         model_calls=len(receipts), model_question_bytes=sum(x.get('bytes', 0) for x in receipts),
                         model_failed=sum(x['status'] == 'failed' for x in receipts), input_tokens=sum((x.get('usage') or {}).get('input_tokens', 0) for x in receipts),
                         boards=len(boards), employers_with_board=bool(boards), employers_with_job_markup=bool(native),
                         employers_with_known_board=bool(known), known_board_found=bool(known & set(boards)))
            total['provider_cost_microusd'] += round(1e6 * sum((x.get('usage') or {}).get('cost', 0) for x in receipts))
            total['estimated_cost_microusd'] += round(1e6 * sum(x.get('estimated_usd', 0) for x in receipts))
            reasons[r['why']] += 1
            per.append({'id': ident, 'stratum': e.get('stratum'), 'why': r['why'], 'requests': len(attempts), 'parsed': parsed, 'calls': len(receipts), 'boards': boards,
                        'known': sorted(known), 'job_markup_pages': native, 'seconds': round((r['finished_at'] - r['started_at']).total_seconds(), 1),
                        'statuses': dict(Counter(f'{a["purpose"]}:{a["failure_reason"] or a["status_code"]}' for a in attempts))})
        base = json.loads((work / 'baseline.json').read_text())['tables']
        now = m5.table_digests(conn, UNCHANGED)
    pct = lambda xs, p: round(statistics.quantiles(xs, n=100)[p - 1], 3) if len(xs) > 1 else None
    out = {'stage': stage, 'employers': len(per), 'stopped_because': dict(reasons), 'totals': dict(total), 'request_results': dict(fail),
           'request_seconds': {'p50': pct(latency, 50), 'p95': pct(latency, 95)}, 'model_seconds': {'p50': pct(model_s, 50), 'p95': pct(model_s, 95)},
           'evidence_violations': dict(bad), 'monitored_data_unchanged': {t: base[t] == now[t] for t in UNCHANGED}}
    (work / f'pilot-report-{stage}.json').write_text(json.dumps({**out, 'per_employer': per, 'at': datetime.now().isoformat()}, indent=1))
    print(json.dumps(out, indent=1))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--work', type=Path, required=True)
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('replay').add_argument('captures', type=Path, nargs='+')
    for name in ('preflight', 'crawl', 'verify'):
        s = sub.add_parser(name)
        s.add_argument('employers', type=Path)
        s.add_argument('approval', type=Path)
    sub.add_parser('report').add_argument('stage', choices=('replay', 'preflight', 'crawl'))
    a = p.parse_args()
    if a.cmd == 'replay':
        replay(a.work, a.captures)
    elif a.cmd == 'report':
        report(a.work, a.stage)
    else:
        live(a.work, a.cmd, a.employers, a.approval)


if __name__ == '__main__':
    main()
