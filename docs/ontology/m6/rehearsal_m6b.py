"""Routing, lead-plan and activation-gate rehearsal on the M6a disposable restore. No network, never production.

First run `rehearsal.py --work DIR restore BACKUP.dump MANIFEST.json`, then `rehearsal_m6b.py --work DIR SNAPSHOTS.json`.
Entries of SNAPSHOTS.json marked "supplement": true are reported separately from the M6a snapshot.
Identity checks, reviews and job pages are fixtures. Only counts and timings are printed, never names.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import time

import rehearsal as m6a
from rehearsal import ACTOR, ROOT, connect, content, counts, finish, m5, reconcile, refused, source_rows, spawn  # noqa: F401
from jobwatch.discovery.employer_seeds import submission
from jobwatch.postgres.auto_activation import AutoActivationPolicy, stage_auto_candidates
from jobwatch.postgres.collection import fetch
from jobwatch.feeds import HTTPStatusError
from jobwatch.postgres.employer_registration import create_reviewed_employer, latest_review, register_candidate, review_registration
from jobwatch.postgres.publisher import CollectionError, Collector
from jobwatch.postgres.source_registration import route_batch, route_registration, stage_verified_board, workday_leads

S = r'([A-Za-z0-9_.-]+)'
# Written separately from board_addresses.py on purpose: (provider, is posting) -> pattern with an optional "eu" group.
WANT = {
    ('greenhouse', 1): rf'https://(?:job-)?boards\.(?P<eu>eu\.)?greenhouse\.io/{S}/jobs/\d+/?(?:\?.*)?',
    ('greenhouse', 0): rf'https://(?:job-)?boards\.(?P<eu>eu\.)?greenhouse\.io/{S}/?',
    ('ashby', 1): rf'https://jobs\.ashbyhq\.com/{S}/[^/?]+(?:/application)?/?(?:\?.*)?',
    ('ashby', 0): rf'https://jobs\.ashbyhq\.com/{S}/?',
    ('lever', 1): rf'https://jobs\.(?P<eu>eu\.)?lever\.co/{S}/[^/?]+(?:/apply)?/?(?:\?.*)?',
    ('lever', 0): rf'https://jobs\.(?P<eu>eu\.)?lever\.co/{S}/?',
    ('workable', 1): rf'https://apply\.workable\.com/{S}/j/[^/]+/?',
    ('workable', 0): rf'https://apply\.workable\.com/{S}/?',
    ('smartrecruiters', 1): rf'https://(?:jobs|www|careers)\.smartrecruiters\.com/{S}/\d+(?:-[^/]+)?/?(?:\?.*)?',
    ('smartrecruiters', 0): rf'https://(?:jobs|www|careers)\.smartrecruiters\.com/{S}/?'}
CUSTOM = {'www.riverlane.com': ('riverlane', 'eu'), 'stripe.com': ('stripe', 'global'),
          'www.janestreet.com': ('janestreet', 'global'), 'careers.ocadogroup.com': ('ocadogroup', 'eu')}


def wanted(kind, row):
    """(provider, board, region) the source row itself states, or None."""
    if kind not in ('stapply_postings', 'ats_companies'):
        return None
    posting = kind == 'stapply_postings'
    provider, url = (row['ats_type'] if posting else row['ats']), row['url']
    if provider == 'workday':
        hit = re.fullmatch(r'https://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9][\w-]*)' +
                           (r'/job/.*_[A-Za-z0-9.-]+' if posting else '/?'), url)
        return hit and (provider, '.'.join(hit.groups()), 'global')
    hit = re.fullmatch(WANT[provider, posting], url)
    if hit:
        return provider, hit[hit.lastindex], 'eu' if hit.groupdict().get('eu') else 'global'
    own = CUSTOM.get(url.split('/')[2]) if provider == 'greenhouse' and posting else None
    return own and (provider, *own)


def route_all(work, ids):
    with connect(m5.config(work, 'jobwatch_collector')) as conn:
        out = Counter()
        for i in range(0, len(ids), 500):
            out.update(route_batch(conn, ids[i:i + 500]))
        return dict(out)


def links(conn):
    return conn.execute("SELECT count(*) n,md5(string_agg(md5(x::text),'' ORDER BY registration)) h FROM jobwatch.employer_registration_board_links x").fetchone()


def boards(conn, ids=None):
    """Distinct routed boards by provider and region, and how many already belong to a source."""
    rows = conn.execute("""SELECT DISTINCT b.board_key,b.provider,b.region,b.source_id FROM jobwatch.employer_registration_board_links l
        JOIN jobwatch.discovered_boards b USING(board_key) WHERE %s::text[] IS NULL OR l.registration=ANY(%s)""", (ids, ids)).fetchall()
    return {'total': len(rows), 'by_provider_region': dict(sorted(Counter(f"{r['provider']}/{r['region']}" for r in rows).items())),
            'already_a_source': sum(r['source_id'] is not None for r in rows)}


def trace(conn, snaps, status):
    """Follow every link back to its source row, and every unrouted registration back to a reason."""
    files = {(s['kind'], sha256(Path(s['path']).read_bytes()).hexdigest()): source_rows(s) for s in snaps}
    bad, reasons, conflicts = Counter(), Counter(), Counter()
    sources = {(r['provider'], r['board'].lower()): r for r in conn.execute('SELECT provider,board,region FROM jobwatch.sources')}
    for r in conn.execute("""SELECT r.registration_id,r.source_kind,r.snapshot_sha256,r.row_locator,r.provider_hint,l.board_key,l.routing_policy,
            b.provider,b.board,b.region,b.directory_provenance,p.stored_bytes,p.sha256 FROM jobwatch.employer_registrations r
            JOIN jobwatch.document_versions d ON d.document_version_id=r.projection JOIN jobwatch.payloads p ON p.sha256=d.payload
            LEFT JOIN jobwatch.employer_registration_board_links l ON l.registration=r.registration_id
            LEFT JOIN jobwatch.discovered_boards b ON b.board_key=l.board_key""").fetchall():
        kind, row = r['source_kind'], files[r['source_kind'], r['snapshot_sha256']][int(r['row_locator'].split(':')[1]) - 1]
        want, payload = wanted(kind, row), json.loads(bytes(r['stored_bytes']))
        if r['board_key']:
            known = sources.get((r['provider'], r['board'].lower()))
            for label, ok in (('stated address', bool(want) and (want[0], want[1].lower(), want[2]) == (r['provider'], r['board'].lower(), r['region'])),
                              ('spelling', bool(want) and (r['provider'] != 'workday' or r['board'] == (known['board'] if known else want[1]))),
                              ('retained URL', payload['url'] == row['url']), ('payload digest', sha256(bytes(r['stored_bytes'])).hexdigest() == r['sha256']),
                              ('board provenance', 'registration:' + kind in r['directory_provenance']),
                              ('policy', r['routing_policy'] == 'exact-provider-address-v1')):
                bad[label] += not ok
        elif status[r['registration_id']] == 'conflicting_scope':
            other = conn.execute('SELECT board,region FROM jobwatch.discovered_boards WHERE board_key=%s', (f'{want[0]}:{want[1].lower()}',)).fetchone() \
                or sources[want[0], want[1].lower()]
            conflicts[f"{kind}: {want[0]} says {want[2]}, board is {other['region']}" if want[2] != other['region'] else f'{kind}: {want[0]} spelling'] += 1
        else:
            url = row.get('url') or ''
            bad['missed address'] += want is not None and '#' not in url   # M6a does not keep links with a fragment
            reasons[f"{kind}: " + ('dataset has no board' if kind in ('gender_pay_gap', 'govuk_orgs') else
                                   'link with a fragment, dropped by M6a' if '#' in url else
                                   'Workable short link' if '/j/' in url and 'workable' in url else
                                   'Greenhouse link on the employer site' if row.get('ats_type') == 'greenhouse' else
                                   f"unusable {row.get('ats') or row.get('ats_type')} address")] += 1
    return {'checks': 7, 'mismatches': {k: v for k, v in bad.items() if v}, 'unresolved': dict(reasons), 'conflicts': dict(conflicts)}


def statuses(work, ids):
    with connect(m5.config(work, 'jobwatch_collector')) as conn:
        return {i: route_registration(conn, i)['status'] for i in ids}


def verify(conn, key, site):
    conn.execute("""UPDATE jobwatch.discovered_boards SET identity_status='verified_official_link',identity_checked_at=now(),
        identity_evidence='Rehearsal fixture',official_website=%s,careers_url=%s,probe_status='active_uk_relevant',
        priority_vacancies=1,uk_vacancies=1,total_vacancies=1 WHERE board_key=%s""", (site, site + '/careers', key))


def gates(work, admin):
    """Fixture verification of real routed boards. Everything must stop at review, and nothing may become monitored."""
    out = {}
    policy = AutoActivationPolicy(max_monitored_boards=10**6, max_total_listed_postings=10**7, max_activations_per_run=10**6)   # caps must not hide a gate
    monitored = lambda: admin.execute("SELECT count(*) n FROM jobwatch.sources WHERE status='monitored'").fetchone()['n']
    before = monitored()
    with connect(m5.config(work, 'jobwatch_owner')) as own, connect(m5.config(work, 'jobwatch_collector')) as col:
        stage = lambda: stage_auto_candidates(own, policy=policy, dry_run=False)
        r = stage()
        out['routed_only'] = {'evaluated': r['evaluated'], 'staged': len(r['staged'])}
        free = own.execute("""SELECT board_key,provider FROM jobwatch.discovered_boards b WHERE source_id IS NULL
            AND EXISTS(SELECT 1 FROM jobwatch.employer_registration_board_links l WHERE l.board_key=b.board_key) ORDER BY 1""").fetchall()
        with col.transaction():
            for i, b in enumerate(free):
                verify(col, b['board_key'], f'https://employer{i}.example.org')
        site = {b['board_key']: f'https://employer{i}.example.org' for i, b in enumerate(free)}
        r = stage()
        out['all_verified_without_review'] = {'evaluated': r['evaluated'], 'staged': len(r['staged']), 'reasons': r['deferral_reasons']}
        reg = lambda key: own.execute("""SELECT registration_id FROM jobwatch.employer_registration_board_links l JOIN jobwatch.employer_registrations r
            ON r.registration_id=l.registration WHERE board_key=%s ORDER BY 1""", (key,)).fetchall()
        one = {p: next(b['board_key'] for b in free if b['provider'] == p and len(reg(b['board_key'])) == 1) for p in ('ashby', 'workday', 'smartrecruiters', 'greenhouse', 'workable')}
        auto = lambda key: next((d['reasons'] for d in stage()['deferred'] if d['board_key'] == key), ['staged'])
        # An employer created through M6a has no careers URL, so an accepted review is not enough.
        made = {}
        for p, key in one.items():
            eid, _ = create_reviewed_employer(own, reg(key)[0]['registration_id'], slug=f'm6b-{p}', name=f'M6b {p}', reason='Rehearsal fixture',
                                              actor=ACTOR, expected_review_id=None)
            made[p] = eid
        out['accepted_review_without_site'] = {p: refused(lambda: stage_verified_board(own, one[p], employer_id=made[p], actor=ACTOR)) for p in one}
        out['auto_after_accepted_review'] = auto(one['ashby'])
        with own.transaction():
            own.execute("SELECT set_config('jobwatch.actor',%s,true)", (ACTOR,))
            for p in ('ashby', 'workday', 'smartrecruiters'):
                own.execute('UPDATE jobwatch.employers SET careers_url=%s WHERE id=%s', (site[one[p]] + '/jobs', made[p]))
        out['wrong_expected_employer'] = refused(lambda: stage_verified_board(own, one['workday'], employer_id=made['ashby'], actor=ACTOR))
        for p in ('workday', 'smartrecruiters'):
            sid = stage_verified_board(own, one[p], employer_id=made[p], actor=ACTOR)
            assert sid == stage_verified_board(own, one[p], employer_id=made[p], actor=ACTOR)
            out.setdefault('owner_staged', {})[p] = own.execute('SELECT status FROM jobwatch.sources WHERE id=%s', (sid,)).fetchone()['status']
        # Review and site agree: the existing four-provider policy may stage a candidate, never a monitored source.
        out['auto_with_review_and_site'] = [auto(one['ashby']), own.execute("SELECT s.status FROM jobwatch.sources s JOIN jobwatch.discovered_boards b ON b.source_id=s.id WHERE board_key=%s", (one['ashby'],)).fetchone()['status']]
        # A dispute or rejection blocks a board that is not staged yet; the test suite covers one that already is.
        rid = reg(one['greenhouse'])[0]['registration_id']
        for status in ('disputed', 'rejected'):
            review_registration(own, rid, status=status, reason='Rehearsal', actor=ACTOR, expected_review_id=latest_review(own, rid)['review_id'])
            out[status] = auto(one['greenhouse'])
    out['monitored_sources'] = [before, monitored()]
    return out


def sitemap(urls):
    return ('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' +
            ''.join(f'<url><loc>{u}</loc></url>' for u in urls) + '</urlset>')


def leads(work, admin):
    """Frozen plans, checked on every routed Workday board and published once on a monitored source with fixture pages."""
    out, bad = {}, Counter()
    with connect(m5.config(work, 'jobwatch_collector')) as col:
        plans = {}
        for b in col.execute("SELECT DISTINCT b.board_key,b.board FROM jobwatch.discovered_boards b JOIN jobwatch.employer_registration_board_links USING(board_key) WHERE b.provider='workday'").fetchall():
            plan = plans[b['board_key']] = workday_leads(col, b['board'])
            rows = {r['registration_id']: r for r in col.execute("""SELECT r.* FROM jobwatch.employer_registrations r JOIN jobwatch.employer_registration_board_links l
                ON l.registration=r.registration_id WHERE l.board_key=%s AND uk_posting""", (b['board_key'],))}
            ids = [x['url'].rsplit('_', 1)[1] for x in plan]
            early = [rows[x['registration_id']]['early_career_title'] for x in plan if x['registration_id'] in rows]
            for label, ok in (('bound', len(plan) == min(50, len({r['posting_url'].rsplit('_', 1)[1] for r in rows.values()}))), ('distinct', len(ids) == len(set(ids))),
                              ('registered URL', all(rows[x['registration_id']]['posting_url'] == x['url'] for x in plan)),
                              ('early first', early == sorted(early, reverse=True))):
                bad[label] += not ok
        out['plans'] = {'workday_boards': len(plans), 'with_leads': sum(map(bool, plans.values())), 'leads': sum(map(len, plans.values())),
                        'at_the_50_cap': sum(len(p) == 50 for p in plans.values()), 'mismatches': {k: v for k, v in bad.items() if v}}
        mon = col.execute("SELECT * FROM jobwatch.sources WHERE provider='workday' AND status='monitored' ORDER BY id").fetchall()
        out['monitored_sources_leads'] = sorted(len(workday_leads(col, s['board'])) for s in mon)
        src = max(mon, key=lambda s: len(workday_leads(col, s['board'])))
        collector = Collector(m5.config(work, 'jobwatch_collector'), actor=ACTOR)
        advance = None if src['processing_revision'] == collector.processing.revision else src['processing_revision']
        run = collector.register(src['id'], advance_from=advance)
        plan = run.metadata['source']['workday_leads']
        # New evidence after registration must not change the frozen plan.
        site = 'https://{}.{}.myworkdayjobs.com/{}'.format(*src['board'].split('.', 2))
        late = submission('posting', {'company': 'Fixture', 'country_iso': 'GB', 'title': 'Graduate Engineer', 'ats_type': 'workday',
                                      'url': site + '/job/London/Fixture_999999-9'}, source_uri='https://example.org/late', observed_at=datetime.now(timezone.utc))
        rid, _ = register_candidate(col, late, actor=ACTOR)
        assert route_registration(col, rid)['status'] == 'routed'
        again = collector.register(src['id'], run_id=run.id, advance_from=advance)
        out['frozen'] = {'leads': len(plan), 'unchanged_after_new_registration': again.metadata == run.metadata,
                         'new_plan_differs': workday_leads(col, src['board']) != plan}
        # Sitemap pages replay retained first-party JSON-LD. Half the unlisted leads get a page, a quarter are gone, a quarter fail.
        kept = {r['native_id']: json.loads(bytes(r['evidence'])) for r in col.execute("""SELECT p.native_id,v.evidence FROM jobwatch.postings p
            JOIN jobwatch.posting_versions v ON v.id=p.current_version_id WHERE p.source_id=%s""", (src['id'],))}
        by_id = {x['url'].rsplit('_', 1)[1]: x for x in plan}
        shared = sorted(kept.keys() & by_id.keys())
        by_route = set(shared[::2])                # known postings that only the dataset still lists
        listed = [k for k in sorted(kept) if k not in by_route][:60]
        page = lambda ld: f'<script type="application/ld+json">{json.dumps(ld)}</script>'
        pages = {site + '/siteMap.xml': sitemap(kept[k]['job_url'] for k in listed), **{kept[k]['job_url']: page(kept[k]['json_ld']) for k in listed}}
        fresh = [k for k in sorted(by_id) if k not in listed]
        sample = next(iter(kept.values()))['json_ld']
        for i, k in enumerate(fresh):
            pages[by_id[k]['url']] = (page(kept[k]['json_ld']) if k in kept else page(sample) if i % 4 < 2 else HTTPStatusError(404) if i % 4 == 2 else HTTPStatusError(503))

        def read(url, **_):
            if isinstance(pages[url], Exception):
                raise pages[url]
            return pages[url]
        ob = fetch(run, collector.processing, get_text=read, pause=lambda _: None)
        before = {r['posting_key']: r['status'] for r in col.execute('SELECT posting_key,status FROM jobwatch.postings WHERE source_id=%s', (src['id'],))}
        forged = next(r for r in ob.records if b'"registration_id"' in bytes(r.evidence))
        import dataclasses
        other = dataclasses.replace(forged, evidence=bytes(forged.evidence).replace(json.loads(forged.evidence)['registration_id'].encode(), rid.encode()))
        try:
            collector.publish(dataclasses.replace(ob, records=tuple(other if r is forged else r for r in ob.records)))
            raise SystemExit('expected a refusal')
        except CollectionError as e:
            out['unplanned_lead'] = str(e)[:60]
        out['published'] = collector.publish(ob)
        out['coverage'] = {k: v for k, v in ob.coverage['enumeration'].items() if k.startswith('dataset') or k == 'job_urls'}
        rows = col.execute("""SELECT p.posting_key,p.status,v.evidence FROM jobwatch.postings p JOIN jobwatch.posting_versions v ON v.id=p.current_version_id
            WHERE p.last_seen_run_id=%s""", (run.id,)).fetchall()
        led = [json.loads(bytes(r['evidence'])) for r in rows if b'"registration_id"' in bytes(r['evidence'])]
        out['lead_postings'] = {'published': len(led), 'known_before': len(by_route), 'traced_to_registration': sum(bool(col.execute(
            """SELECT 1 FROM jobwatch.employer_registrations r JOIN jobwatch.employer_registration_board_links l ON l.registration=r.registration_id
               WHERE registration_id=%s AND posting_url=%s AND board_key=%s""", (x['registration_id'], x['job_url'], 'workday:' + src['board'].lower())).fetchone()) for x in led)}
        after = {r['posting_key']: r['status'] for r in col.execute('SELECT posting_key,status FROM jobwatch.postings WHERE source_id=%s', (src['id'],))}
        out['closed_by_absence'] = sum(before[k] == 'listed' and after[k] != 'listed' for k in before)
        out['events'] = {f"{r['category']}/{r['kind']}": r['n'] for r in col.execute('SELECT category,kind,count(*) n FROM jobwatch.posting_events WHERE run_id=%s GROUP BY 1,2', (run.id,))}
    return out


def run(work, path):
    snaps = json.loads(path.read_text())
    for s in snaps:
        s['limit'] = min(s['limit'], len(source_rows({**s, 'limit': 10**9})))
    report = {}
    with connect(m5.config(work, 'postgres')) as conn:
        if counts(conn)['employer_registrations']:
            raise SystemExit('Start from a fresh restore')
        public = m5.table_digests(conn, m5.PUBLIC[1:])
        # The two postings files share a cursor name, so the supplement runs from its own directory.
        extra = work / 'supplement'
        extra.mkdir()
        (extra / 'sock').symlink_to((work / 'sock').resolve())
        with ThreadPoolExecutor() as pool:
            list(pool.map(finish, [spawn(extra if s.get('supplement') else work, s) for s in snaps]))
        rec = {}
        for s in snaps:
            r = reconcile(conn, [s])[s['kind']]
            rec[('supplement ' if s.get('supplement') else '') + s['kind']] = {k: r[k] for k in ('registered', 'missing', 'duplicated', 'mismatches')}
        report['imported'] = rec
        conn.execute('ANALYZE')
        before, evidence = counts(conn), content(conn)
        group = defaultdict(list)
        shas = {sha256(Path(s['path']).read_bytes()).hexdigest() for s in snaps if s.get('supplement')}
        for r in conn.execute('SELECT registration_id,source_kind,snapshot_sha256 FROM jobwatch.employer_registrations ORDER BY 1'):
            group['supplement' if r['snapshot_sha256'] in shas else r['source_kind']].append(r['registration_id'])
        # 1. Inventory before postings, rolled back, to see whether the order matters.
        order = ('stapply_postings', 'ats_companies', 'gender_pay_gap', 'govuk_orgs')
        with connect(m5.config(work, 'jobwatch_collector')) as c, c.transaction(force_rollback=True):
            report['inventory_first_rolled_back'] = {k: dict(Counter(route_registration(c, i)['status'] for i in group[k])) for k in ('ats_companies', 'stapply_postings')}
        # 2. Postings first. Two workers race over the same rows in opposite order.
        started = time.monotonic()
        report['routing_race'] = {}
        with ThreadPoolExecutor() as pool:
            for k in (*order, 'supplement'):
                report['routing_race'][k] = list(pool.map(lambda ids: route_all(work, ids), [group[k], group[k][::-1]]))
        report['routing_seconds'] = round(time.monotonic() - started, 1)
        main = [i for k in order for i in group[k]]
        report['boards_snapshot'], report['boards_supplement'], report['boards_all'] = boards(conn, main), boards(conn, group['supplement']), boards(conn)
        # 3. Replay changes nothing, then trace every row.
        snap = links(conn), counts(conn), conn.execute('SELECT md5(string_agg((to_jsonb(b)-%s)::text,%s ORDER BY board_key)) h FROM jobwatch.discovered_boards b', ('last_directory_seen_at', '')).fetchone()
        state = statuses(work, main + group['supplement'])
        report['replay'] = {k: dict(Counter(state[i] for i in group[k])) for k in (*order, 'supplement')}
        report['replay_changed_nothing'] = snap == (links(conn), counts(conn), conn.execute('SELECT md5(string_agg((to_jsonb(b)-%s)::text,%s ORDER BY board_key)) h FROM jobwatch.discovered_boards b', ('last_directory_seen_at', '')).fetchone())
        report['trace'] = trace(conn, snaps, state)
        after = counts(conn)
        report['rows_added_by_routing'] = {t: after[t] - before[t] for t in after if after[t] != before[t]}
        report['registration_evidence_unchanged'] = content(conn) == evidence
        report['public_tables_unchanged'] = m5.table_digests(conn, m5.PUBLIC[1:]) == public
        report['workday_leads'] = leads(work, conn)
        (work / 'report-m6b.json').write_text(json.dumps(report, indent=1, default=str))
        report['activation_gates'] = gates(work, conn)
        from database_backup import fingerprint
        try:
            report['backup_fingerprint'] = sorted(fingerprint(conn)['tables'])
        except Exception as e:
            report['backup_fingerprint'] = f'{type(e).__name__}: {e}'
    (work / 'report-m6b.json').write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps(report, indent=1, default=str))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('snapshots', type=Path)
    a = p.parse_args()
    run(a.work, a.snapshots)
