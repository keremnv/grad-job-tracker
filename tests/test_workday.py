"""Offline tests for the standards-based Workday adapter (sitemap + schema.org JobPosting)."""
from datetime import datetime, timezone
import json
import unittest

from jobwatch import feeds, workday
from jobwatch.feeds import FeedUnavailable, HTTPStatusError
from jobwatch.postgres import collection
from jobwatch.postgres.material import compare

NS = 'http://www.sitemaps.org/schemas/sitemap/0.9'


def sitemap(*locs):
    body = ''.join(f'<url><loc>{loc}</loc></url>' for loc in locs)
    return f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="{NS}">{body}</urlset>'


def job_page(posting=None, extra_blocks=()):
    blocks = list(extra_blocks)
    if posting is not None:
        blocks.append(json.dumps(posting))
    scripts = ''.join(f'<script type="application/ld+json">{b}</script>' for b in blocks)
    return f'<html><head>{scripts}</head><body>Workday</body></html>'


def ld(title='Software Engineer Graduate Scheme (Manchester)', req='163389', description='Join our 2027 scheme &amp; build things.',
       posted='2026-11-20', valid='2026-12-14', locality='Manchester', country='United Kingdom'):
    obj = {'@context': 'http://schema.org', '@type': 'JobPosting', 'title': title,
           'identifier': {'@type': 'PropertyValue', 'name': title, 'value': req},
           'hiringOrganization': {'@type': 'Organization', 'name': 'EXAMPLE BANK PLC', 'sameAs': ''},
           'employmentType': 'FULL_TIME',
           'jobLocation': {'@type': 'Place', 'address': {'@type': 'PostalAddress', 'addressCountry': country,
                                                          'addressLocality': locality}}}
    if description is not None:
        obj['description'] = description
    if posted is not None:
        obj['datePosted'] = posted
    if valid is not None:
        obj['validThrough'] = valid
    return obj


BASE = 'https://acme.wd3.myworkdayjobs.com/Graduate_careers'
ENTRY = {'provider': 'workday', 'board': 'acme.wd3.Graduate_careers', 'region': 'global', 'company': 'Acme Bank'}


class FakeText:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def __call__(self, url, **kwargs):
        self.calls.append(url)
        value = self.pages[url]
        if isinstance(value, Exception):
            raise value
        return value


class WorkdayIdentityTests(unittest.TestCase):
    def test_board_parsing_is_tenant_generic(self):
        site = workday.parse_board('acme.wd3.Graduate_careers')
        self.assertEqual(site.host, 'acme.wd3.myworkdayjobs.com')
        self.assertEqual(site.sitemap_url, BASE + '/siteMap.xml')
        other = workday.parse_board('nvidia.wd5.NVIDIAExternalCareerSite')
        self.assertEqual(other.instance, 'wd5')
        for bad in ('acme', 'acme.wd3', 'Acme.wd3.Site', 'acme.xx3.Site', 'acme.wd3.Site/x', 'acme.wd3.'):
            with self.assertRaises(ValueError):
                workday.parse_board(bad)

    def test_job_links_are_validated_against_tenant_and_site(self):
        site = workday.parse_board(ENTRY['board'])
        url = BASE + '/job/Bristol/Data-Science---AI-Graduate-Scheme--Bristol-_163351-1'
        self.assertEqual(workday.job_link(url, site), (url, '163351-1'))
        no_location = BASE + '/job/Data-Science_163351-1'
        self.assertEqual(workday.job_link(no_location, site)[1], '163351-1')
        localized = 'https://acme.wd3.myworkdayjobs.com/en-US/Graduate_careers/job/Leeds/Role_163311-1'
        self.assertEqual(workday.job_link(localized, site)[1], '163311-1')
        for bad in (
            'https://evil.wd3.myworkdayjobs.com/Graduate_careers/job/X/Role_1-1',  # other tenant
            'https://acme.wd3.myworkdayjobs.com/USA_Careers/job/X/Role_1-1',  # other career site
            BASE + '/job/X/Role_1-1?source=x',  # query
            BASE + '/page/abc',  # not a job page
            BASE + '/job/X/NoIdentifier',
            'http://acme.wd3.myworkdayjobs.com/Graduate_careers/job/X/Role_1-1',
        ):
            with self.assertRaises(ValueError, msg=bad):
                workday.job_link(bad, site)

    def test_sitemap_rejects_dtd_indexes_and_conflicts_and_counts_non_job_urls(self):
        site = workday.parse_board(ENTRY['board'])
        jobs, non_job = workday.parse_sitemap(sitemap(BASE + '/job/A/One_1-1', BASE, BASE + '/job/B/Two_2-1'), site)
        self.assertEqual(sorted(jobs), ['1-1', '2-1'])
        self.assertEqual(non_job, 1)
        with self.assertRaises(ValueError):
            workday.parse_sitemap('<!DOCTYPE x [<!ENTITY a "b">]>' + sitemap(), site)
        with self.assertRaises(ValueError):
            workday.parse_sitemap(f'<sitemapindex xmlns="{NS}"><sitemap><loc>{BASE}/x.xml</loc></sitemap></sitemapindex>', site)
        with self.assertRaises(ValueError):
            workday.parse_sitemap(sitemap(BASE + '/job/A/One_1-1', BASE + '/job/B/Other_1-1'), site)
        with self.assertRaises(ValueError):
            workday.parse_sitemap('<urlset', site)

    def test_job_posting_extraction(self):
        self.assertEqual(workday.extract_job_posting(job_page(ld()))['title'], ld()['title'])
        graph = {'@context': 'http://schema.org', '@graph': [{'@type': 'Organization'}, ld()]}
        self.assertEqual(workday.extract_job_posting(job_page(graph))['identifier']['value'], '163389')
        self.assertIsNone(workday.extract_job_posting(job_page(None, ['{"@type": "Organization"}', 'not json'])))
        with self.assertRaises(ValueError):
            workday.extract_job_posting(job_page(ld(), [json.dumps(ld(title='Different'))]))


class WorkdayCollectionTests(unittest.TestCase):
    def setUp(self):
        self.urls = {
            'complete': BASE + '/job/Manchester/Software-Engineer-Graduate-Scheme_163389-1',
            'partial': BASE + '/job/Leeds/Cyber-Security-Graduate_163311-1',
            'nojp': BASE + '/job/Leeds/Expired_160000-1',
            'gone': BASE + '/job/Leeds/Removed_160001-1',
        }
        self.pages = {
            BASE + '/siteMap.xml': sitemap(*self.urls.values()),
            self.urls['complete']: job_page(ld()),
            self.urls['partial']: job_page(ld(title='Cyber Security Engineer Graduate Scheme (Leeds)', req='163311',
                                              description=None, locality='Leeds')),
            self.urls['nojp']: job_page(None),
            self.urls['gone']: HTTPStatusError(404),
        }

    def collect(self, pages=None, entry=ENTRY):
        stats = {}
        fake = FakeText(pages or self.pages)
        rows = feeds.collect_board(entry, get_text=fake, pause=lambda _: None, stats=stats)
        return rows, stats, fake

    def test_positive_only_collection_records_three_separate_properties(self):
        rows, stats, fake = self.collect()
        self.assertEqual(sorted(r.external_id for r in rows), ['163311-1', '163389-1'])
        self.assertEqual(stats['source_records'], 3)  # retrieved pages: 2 postings + 1 page without JobPosting
        self.assertEqual(stats['skipped_non_vacancies'], 1)
        cov = stats['coverage']
        self.assertEqual(cov['enumeration']['status'], 'below_known_cap_unverified')
        self.assertFalse(cov['enumeration']['independently_verified'])
        self.assertEqual(cov['enumeration']['job_urls'], 4)
        self.assertEqual(cov['vacancy_evidence']['complete'], 1)
        self.assertEqual(cov['vacancy_evidence']['partial'], 1)
        self.assertEqual(cov['vacancy_evidence']['partial_missing_fields'], {'description': 1})
        self.assertEqual(cov['vacancy_evidence']['gone_since_enumeration'], 1)
        self.assertEqual(cov['absence'], {'absence_safe': False, 'basis': 'sitemap_absence_is_not_closure'})
        self.assertEqual(fake.calls[0], BASE + '/siteMap.xml')
        posting = next(r for r in rows if r.external_id == '163389-1')
        self.assertEqual(posting.key, 'workday:acme.wd3.graduate_careers:163389-1')
        self.assertEqual(posting.description, 'Join our 2027 scheme & build things.')
        self.assertEqual(posting.raw['json_ld']['description'], 'Join our 2027 scheme &amp; build things.')  # original kept
        self.assertEqual(posting.location, 'Manchester, United Kingdom')
        self.assertEqual(posting.countries, ('United Kingdom',))
        self.assertEqual(posting.source_dates, {'datePosted': '2026-11-20', 'validThrough': '2026-12-14'})
        self.assertEqual(posting.published_at, '2026-11-20')
        self.assertEqual(posting.employment_type, 'FULL_TIME')

    def test_dataset_leads_are_deduplicated_and_attributed(self):
        url = BASE + '/job/Leeds/Other-Graduate_12345-1'
        pages = dict(self.pages, **{url: job_page(ld(req='12345'))})
        leads = [{'registration_id': 'a'*64, 'url': url},
                 {'registration_id': 'b'*64, 'url': self.urls['complete']}]
        rows, stats, fake = self.collect(pages, {**ENTRY, 'workday_leads': leads})
        self.assertEqual(len(rows), 3)
        row = next(r for r in rows if r.external_id == '12345-1')
        self.assertEqual(row.raw['registration_id'], 'a'*64)
        self.assertNotIn('sitemap_url', row.raw)
        self.assertEqual(workday.workday_posting(ENTRY, row.raw), row)
        self.assertEqual(fake.calls.count(self.urls['complete']), 1)
        cov = stats['coverage']['enumeration']
        self.assertEqual((cov['job_urls'], cov['dataset_leads_offered'],
                          cov['dataset_leads_outside_sitemap'], cov['dataset_leads_positive']), (4, 2, 1, 1))
        self.assertFalse(stats['coverage']['absence']['absence_safe'])

    def test_unavailable_leads_neither_fail_nor_loosen_the_sitemap_collection(self):
        leads = [{'registration_id': f'{i:064x}', 'url': f'{BASE}/job/Leeds/Old_{i}'} for i in range(1, 31)]
        def broken(count):
            # Every lead page fails, together with `count` of the four sitemap pages.
            down = [x['url'] for x in leads] + sorted(self.urls.values())[:count]
            return {**self.pages, **{u: HTTPStatusError(503) for u in down}}
        rows, stats, _ = self.collect(broken(0), {**ENTRY, 'workday_leads': leads})
        self.assertEqual({r.external_id for r in rows}, {r.external_id for r in self.collect()[0]})
        self.assertEqual(stats['coverage']['enumeration']['dataset_leads_failed'], 30)
        self.assertEqual(stats['coverage']['vacancy_evidence']['unavailable'], 0)
        with self.assertRaisesRegex(ValueError, 'too many'):
            self.collect(broken(3), {**ENTRY, 'workday_leads': leads})

    def test_invalid_lead_is_rejected_before_any_http(self):
        fake = FakeText(self.pages)
        with self.assertRaises(ValueError):
            workday.collect_workday({**ENTRY, 'workday_leads': [
                {'registration_id': 'a'*64, 'url': 'https://evil.wd3.myworkdayjobs.com/Graduate_careers/job/Leeds/Other_1'}]},
                get_text=fake, pause=lambda _: None)
        self.assertEqual(fake.calls, [])

    def test_non_graduate_vacancies_are_collected_not_filtered(self):
        url = BASE + '/job/London/Head-of-Operations_166458-1'
        pages = {BASE + '/siteMap.xml': sitemap(url), url: job_page(ld(title='Head of Operations', req='166458'))}
        rows, _, _ = self.collect(pages)
        self.assertEqual([r.title for r in rows], ['Head of Operations'])

    def test_sitemap_at_known_cap_is_marked_possibly_truncated(self):
        urls = [BASE + f'/job/London/{"Graduate-" if i < 3 else ""}Role-{i}_{1000 + i}-1' for i in range(100)]
        pages = {BASE + '/siteMap.xml': sitemap(*urls)}
        pages.update({u: job_page(ld(title=f'Role {i}', req=str(1000 + i))) for i, u in enumerate(urls)})
        rows, stats, _ = self.collect(pages)
        self.assertEqual(len(rows), 3)  # a large site: only the early-career pages are opened
        self.assertEqual(stats['coverage']['job_pages'], {'selected': 3, 'not_read': 97, 'rule': 'early_career_address'})
        self.assertEqual(stats['coverage']['enumeration']['status'], 'at_known_cap_possibly_truncated')

    def test_failures_fail_closed(self):
        with self.assertRaises(ValueError):  # sitemap is mandatory
            self.collect({BASE + '/siteMap.xml': HTTPStatusError(404)})
        rate_limited = dict(self.pages)
        rate_limited[self.urls['complete']] = HTTPStatusError(429)
        with self.assertRaises(ValueError):
            self.collect(rate_limited)
        with self.assertRaisesRegex(ValueError, 'bot challenge'):
            self.collect({BASE + '/siteMap.xml': HTTPStatusError(429, challenge=True)})
        challenged = dict(self.pages)
        challenged[self.urls['partial']] = HTTPStatusError(403, challenge=True)  # never counted as tolerable
        with self.assertRaisesRegex(ValueError, 'bot challenge'):
            self.collect(challenged)
        urls = [BASE + f'/job/London/Role-{i}_{2000 + i}-1' for i in range(5)]
        pages = {BASE + '/siteMap.xml': sitemap(*urls)}
        pages.update({u: HTTPStatusError(500) for u in urls[:3]})
        pages.update({u: job_page(ld(req=str(2000 + i))) for i, u in enumerate(urls) if i >= 3})
        with self.assertRaises(ValueError):  # 3 unavailable > max(2, 10%)
            self.collect(pages)
        pages[urls[0]] = job_page(ld(req='2000'))
        rows, stats, _ = self.collect(pages)  # 2 unavailable is tolerated, positive-only
        self.assertEqual(len(rows), 3)
        self.assertEqual(stats['coverage']['vacancy_evidence']['unavailable'], 2)

    def test_a_refusing_site_is_not_asked_for_the_remaining_pages(self):
        urls = [BASE + f'/job/London/Graduate-Role-{i}_{3000 + i}-1' for i in range(60)]
        pages = {BASE + '/siteMap.xml': sitemap(*urls), **{u: HTTPStatusError(403) for u in urls}}
        fake = FakeText(pages)
        with self.assertRaises(FeedUnavailable) as caught:
            workday.collect_workday(dict(ENTRY), get_text=fake, pause=lambda _: None)
        self.assertEqual(caught.exception.status, 403)
        self.assertEqual(len(fake.calls), 1 + 5)  # sitemap, then one page more than the tolerated four (10% of 40)

    def test_page_selection_is_bounded_and_puts_reviewed_leads_first(self):
        small = {str(i): f'{BASE}/job/London/Role_{i}' for i in range(workday.MAX_PAGES)}
        self.assertEqual(workday.pages_to_read(small), sorted(small))
        large = {str(i): f'{BASE}/job/London/Early-Careers-Analyst_{i}' for i in range(200)}
        large.update({'x1': f'{BASE}/job/Graduate-House/Director_x1', 'x2': f'{BASE}/job/London/Undergraduate-Lecturer_x2',
                      'x3': f'{BASE}/job/London/Lead_x3'})
        chosen = workday.pages_to_read(large, {'x3': None})
        self.assertEqual((len(chosen), chosen[0]), (workday.MAX_PAGES, 'x3'))
        self.assertFalse({'x1', 'x2'} & set(chosen))  # a location or part of a word is not an early-career title

    def test_region_and_evidence_shape_are_enforced(self):
        with self.assertRaises(ValueError):
            self.collect(entry={**ENTRY, 'region': 'eu'})
        with self.assertRaises(ValueError):
            workday.workday_posting(ENTRY, {'job_url': self.urls['complete'], 'sitemap_url': BASE + '/siteMap.xml'})
        with self.assertRaises(ValueError):  # evidence from another career site
            workday.workday_posting(ENTRY, {'job_url': self.urls['complete'],
                                            'sitemap_url': 'https://acme.wd3.myworkdayjobs.com/Other/siteMap.xml',
                                            'json_ld': ld()})

    def test_cross_site_listings_share_requisition_key_but_keep_distinct_postings(self):
        other_entry = {**ENTRY, 'board': 'acme.wd3.Acme_Careers'}
        other_base = 'https://acme.wd3.myworkdayjobs.com/Acme_Careers'
        url = other_base + '/job/Manchester/Software-Engineer-Graduate-Scheme_163389-1'
        rows_a, _, _ = self.collect()
        rows_b, _, _ = self.collect({other_base + '/siteMap.xml': sitemap(url), url: job_page(ld())}, entry=other_entry)
        a = next(r for r in rows_a if r.external_id == '163389-1')
        b = rows_b[0]
        self.assertNotEqual(a.key, b.key)
        self.assertEqual(workday.extra_fields(a)['workday']['cross_site_key'], 'workday:acme:163389')
        self.assertEqual(workday.extra_fields(a)['workday']['cross_site_key'], workday.extra_fields(b)['workday']['cross_site_key'])


class TransportTests(unittest.TestCase):
    def test_request_text_flags_edge_bot_challenges_without_response_text(self):
        from email.message import Message
        from unittest.mock import patch
        from urllib.error import HTTPError
        headers = Message()
        headers['Cf-Mitigated'] = 'challenge'
        with patch.object(feeds, 'urlopen', side_effect=HTTPError(BASE, 429, 'x', headers, None)):
            with self.assertRaises(HTTPStatusError) as ctx:
                feeds.request_text(BASE + '/siteMap.xml')
        self.assertTrue(ctx.exception.challenge)
        self.assertEqual(ctx.exception.status, 429)
        with patch.object(feeds, 'urlopen', side_effect=HTTPError(BASE, 404, 'x', Message(), None)):
            with self.assertRaises(HTTPStatusError) as ctx:
                feeds.request_text(BASE + '/siteMap.xml')
        self.assertFalse(ctx.exception.challenge)


class WorkdayPipelineContractTests(unittest.TestCase):
    def setUp(self):
        self.url = BASE + '/job/Bristol/Data-Science---AI-Graduate-Scheme_163351-1'
        self.pages = {BASE + '/siteMap.xml': sitemap(self.url),
                      self.url: job_page(ld(title='Data Science &amp; AI Graduate Scheme (Bristol)', req='163351'))}
        self.clock = lambda: datetime(2026, 11, 29, 12, tzinfo=timezone.utc)

    def test_fetch_records_is_positive_only_with_coverage(self):
        postings, at, stats, requests, absence_safe = collection.fetch_records(
            ENTRY, get_text=FakeText(self.pages), pause=lambda _: None, clock=self.clock)
        self.assertFalse(absence_safe)
        self.assertEqual(requests, 2)
        self.assertEqual(len(postings), 1)
        self.assertEqual(postings[0].title, 'Data Science & AI Graduate Scheme (Bristol)')
        self.assertIn('enumeration', stats['coverage'])

    def test_normalized_snapshot_keeps_validthrough_as_source_date_not_deadline_claim(self):
        postings, *_ = collection.fetch_records(ENTRY, get_text=FakeText(self.pages), pause=lambda _: None, clock=self.clock)
        snap = collection.normalize_v1(postings[0], '2026-11-29T12:00:00Z')
        self.assertEqual(snap['source_dates']['validThrough'], '2026-12-14')
        self.assertFalse(any(d.get('source_field') == 'application_deadline' for d in snap['deadlines']))
        self.assertFalse(any('2026-12-14' in json.dumps(d) for d in snap['deadlines']))
        extra = snap['extra_fields']['workday']
        self.assertEqual(extra['requisition_id'], '163351')
        self.assertEqual(extra['evidence_completeness'], 'complete')
        self.assertEqual(extra['hiring_organization'], 'EXAMPLE BANK PLC')

    def test_replay_from_retained_evidence_reproduces_the_posting(self):
        postings, *_ = collection.fetch_records(ENTRY, get_text=FakeText(self.pages), pause=lambda _: None, clock=self.clock)
        replayed = collection.replay_native(ENTRY, postings[0].raw)
        self.assertEqual(replayed, postings[0])

    def test_material_comparison_detects_description_and_deadline_changes(self):
        before = {'job_url': self.url, 'sitemap_url': BASE + '/siteMap.xml', 'json_ld': ld()}
        after = {**before, 'json_ld': ld(description='Updated text', valid='2026-12-21')}
        changed, baseline = compare('workday', before, after, workday.REQUEST_VERSION, workday.REQUEST_VERSION)
        self.assertIn('description', changed)
        self.assertIn('validThrough', changed)
        self.assertEqual(baseline, {})
        same, _ = compare('workday', before, json.loads(json.dumps(before)), workday.REQUEST_VERSION, workday.REQUEST_VERSION)
        self.assertEqual(same, {})

    def test_route_and_site_spelling_are_not_material_changes(self):
        listed = {'job_url': BASE + '/job/Leeds/Role_1-1', 'sitemap_url': BASE + '/siteMap.xml', 'json_ld': ld()}
        lead = {'job_url': BASE.replace('Graduate_careers', 'graduate_careers') + '/job/Leeds/Role_1-1',
                'registration_id': 'a' * 64, 'json_ld': ld()}
        self.assertEqual(compare('workday', listed, lead, 'v2', 'v2'), ({}, {}))
        moved = {**lead, 'job_url': BASE + '/job/London/Role_1-1'}
        self.assertEqual(list(compare('workday', listed, moved, 'v2', 'v2')[0]), ['job_url'])

    def test_other_providers_keep_empty_extra_fields_and_unchanged_digest_shape(self):
        posting = feeds.Posting('Co', 'greenhouse', 'co', '1', 'T', 'London', 'https://job-boards.greenhouse.io/co/jobs/1')
        self.assertEqual(collection.normalize_v1(posting, '2026-11-29T12:00:00Z')['extra_fields'], {})
        self.assertEqual(collection.REQUESTS['workday'], 'workday:sitemap-jsonld-early-careers-v3')
        self.assertTrue(feeds.public_url(BASE))


if __name__ == '__main__':
    unittest.main()
