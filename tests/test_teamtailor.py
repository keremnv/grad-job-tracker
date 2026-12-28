"""Synthetic feeds only. The shape follows third-party source, not a captured Teamtailor response, so passing here qualifies nothing live."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest

from jobwatch import feeds, filtering
from jobwatch.discovery.board_addresses import PROVIDERS
from jobwatch.teamtailor import MAX_JOBS, PAGE_SIZE, collect_teamtailor, native_id, page_url, parse_feed, pilot_snapshot, teamtailor_posting

HOST = 'careers.example.org'
ENTRY = {'provider': 'teamtailor', 'board': HOST, 'company': 'Example Ltd'}
UK = '<tt:location><tt:name>HQ</tt:name><tt:address/><tt:zip/><tt:city>Leeds</tt:city><tt:country>United Kingdom</tt:country></tt:location>'


def item(n=1, *, title='Graduate Engineer &amp; Analyst', link=None, guid=None, places=UK, description='<![CDATA[<p>Build <b>things</b></p>]]>', extra=''):
    return (f'<item><title>{title}</title><description>{description}</description><pubDate>Fri, 25 Dec 2026 09:30:00 +0100</pubDate>'
            f'<link>{link or f"https://{HOST}/jobs/{n}-graduate"}</link><remoteStatus>hybrid</remoteStatus><guid isPermaLink="false">{guid or f"g-{n}"}</guid>'
            f'<tt:locations>{places}</tt:locations><tt:department>Technology</tt:department><tt:role>Early careers</tt:role>{extra}</item>')


def feed(*items):
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel><title>Jobs</title>'
            + ''.join(items) + '</channel></rss>')


class Site:
    """Answers by offset, like the documented feed. `ignore_offset` repeats the first page; `cap` returns fewer jobs than asked for."""
    def __init__(self, items, cap=PAGE_SIZE, ignore_offset=False):
        self.items, self.cap, self.ignore, self.asked = items, cap, ignore_offset, []

    def __call__(self, url):
        self.asked.append(url)
        start = 0 if self.ignore else int(url.rsplit('=', 1)[1])
        return feed(*self.items[start:start + self.cap])


def collect(site, entry=ENTRY):
    stats, waits = {}, []
    return collect_teamtailor(entry, get_text=site, pause=waits.append, stats=stats), stats, waits


class TeamtailorTests(unittest.TestCase):
    def test_one_job_keeps_every_field_as_evidence(self):
        jobs, stats, waits = collect(Site([item(7, extra='<tt:novel kind="x"><tt:deep>kept</tt:deep></tt:novel>')]))
        job = jobs[0]
        self.assertEqual((job.key, job.title, job.location, job.countries), (f'teamtailor:{HOST}:7', 'Graduate Engineer & Analyst', 'Leeds, United Kingdom', ('United Kingdom',)))
        self.assertEqual((job.description, job.department, job.team), ('<p>Build <b>things</b></p>', 'Technology', 'Early careers'))
        self.assertEqual((job.published_at, job.source_dates), ('2026-12-25T08:30:00+00:00', {'pubDate': 'Fri, 25 Dec 2026 09:30:00 +0100'}))
        self.assertEqual(filtering.location_judgment(job)[0], 'uk_signal')
        raw = json.dumps(job.raw)
        for kept in ('hybrid', 'isPermaLink', '{https://teamtailor.com/locations}novel', 'kept'):
            self.assertIn(kept, raw)
        self.assertEqual(teamtailor_posting(ENTRY, json.loads(raw)), job)  # a stored item reads back to the same posting
        self.assertEqual((stats['source_records'], len(waits)), (1, 1))

    def test_every_place_is_kept(self):
        second = '<tt:location><tt:name>Lab</tt:name><tt:city>Paris</tt:city><tt:country>France</tt:country></tt:location><tt:location><tt:name>EMEA</tt:name></tt:location><tt:location/>'
        job = collect(Site([item(places=UK + second)]))[0][0]
        self.assertEqual((job.location, job.countries), ('Leeds, United Kingdom; Paris, France; EMEA', ('United Kingdom', 'France')))
        self.assertEqual(collect(Site([item(places='')]))[0][0].location, '')

    def test_pages_are_read_until_nothing_is_new(self):
        rows = [item(n) for n in range(1, 251)]
        jobs, stats, waits = collect(site := Site(rows))
        self.assertEqual([j.external_id for j in jobs], [str(n) for n in range(1, 251)])
        self.assertEqual(site.asked, [page_url(ENTRY, n) for n in (0, 100, 200, 250)])
        self.assertEqual((waits, stats['coverage']['enumeration']['ended']), ([1.0] * 3, 'empty_page'))
        # An undocumented smaller page does not silently cut the list short.
        self.assertEqual(len(collect(Site(rows, cap=40))[0]), 250)

    def test_a_feed_that_ignores_the_offset_says_so(self):
        jobs, stats, _ = collect(site := Site([item(n) for n in range(1, 151)], ignore_offset=True))
        self.assertEqual((len(jobs), len(site.asked), stats['coverage']['enumeration']['ended']), (100, 2, 'repeated_page'))

    def test_oversized_and_misplaced_items_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'oversized'):
            parse_feed(feed(item(description='x' * 4_000_000)))
        with self.assertRaises(ValueError):
            parse_feed(feed().replace('</channel>', '</channel>' + item()))

    def test_absence_is_never_safe(self):
        for site in (Site([]), Site([item()]), Site([item()], ignore_offset=True)):
            coverage = collect(site)[1]['coverage']
            self.assertEqual((coverage['absence']['absence_safe'], coverage['enumeration']['independently_verified']), (False, False))
            self.assertTrue(all(len(p['sha256']) == 64 for p in coverage['enumeration']['pages']))

    def test_a_job_that_moves_between_pages_counts_once_but_never_with_two_versions(self):
        class Moving(Site):
            changed = item(2)
            def __call__(self, url):
                self.asked.append(url)
                return feed(*[[item(1), item(2)], [self.changed, item(3)], []][min(len(self.asked), 3) - 1])
        self.assertEqual([j.external_id for j in collect(Moving([]))[0]], ['1', '2', '3'])
        Moving.changed = item(2, title='Another job')
        with self.assertRaisesRegex(ValueError, 'two versions'):
            collect(Moving([]))
        with self.assertRaisesRegex(ValueError, 'guid names two jobs'):
            collect(Site([item(1, guid='same'), item(2, guid='same')]))

    def test_pilot_requires_terminal_page_and_stable_overlap(self):
        previous = {'1': 'g-1', '2': 'g-2'}
        site = Site([item(1), item(3)])
        jobs, ids = pilot_snapshot(ENTRY, get_text=site, previous=previous, pause=lambda _: None)
        self.assertEqual(ids, {'1': 'g-1', '3': 'g-3'})
        self.assertEqual([j.external_id for j in jobs], ['1', '3'])
        self.assertEqual(len(site.asked), 2)
        for bad in (Site([item(1, guid='other')]), Site([item(1), item(3, guid='g-2')]),
                    Site([item(3)]), Site([item(1)], ignore_offset=True), Site([item(1), item(2)], cap=1)):
            with self.assertRaises(ValueError):
                pilot_snapshot(ENTRY, get_text=bad, previous=previous, pause=lambda _: None)
            self.assertLessEqual(len(bad.asked), 2)

    def test_advert_must_be_a_numbered_job_on_the_exact_host(self):
        for url in ('https://other.example.org/jobs/1-a', 'https://example.org/jobs/1-a', 'https://careers.example.org.evil.net/jobs/1-a', 'http://careers.example.org/jobs/1-a',
                    'https://x@careers.example.org/jobs/1-a', 'https://careers.example.org/jobs/1-a?x=1', 'https://careers.example.org/jobs/1-a#x',
                    'https://careers.example.org/jobs/1-%2Fa', 'https://careers.example.org/jobs/a-1', 'https://careers.example.org/people/1-a', 'https://careers.example.org/jobs/1/2'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                native_id(url, HOST)
            with self.subTest(feed=url), self.assertRaises(ValueError):
                collect(Site([item(1), item(link=url.replace('&', '&amp;'))]))
        self.assertEqual(native_id('https://careers.example.org/jobs/12', HOST), '12')

    def test_anything_but_a_whole_plain_feed_is_an_error_not_an_empty_board(self):
        good = feed(item())
        for text in ('', '<html><body>Just a moment</body></html>', good[:len(good) // 2], good.replace('2.0', '1.0'), good.replace('<channel>', '<channel/><channel>'),
                     '<!DOCTYPE rss [<!ENTITY a "b">]>' + good, None, b'<rss/>', good.replace('Leeds', '<a>' * 9 + '</a>' * 9)):
            with self.subTest(text=str(text)[:40]), self.assertRaises(ValueError):
                parse_feed(text)
        for bad in (item(title=''), item(description=''), item(extra='<title>Second</title>'), item(extra='<link>https://careers.example.org/jobs/2-b</link>'),
                    item().replace('Fri, 25 Dec 2026 09:30:00 +0100', 'soon')):
            with self.subTest(bad=bad[:60]), self.assertRaises(ValueError):
                collect(Site([item(2), bad]))

    def test_budgets(self):
        with self.assertRaisesRegex(ValueError, 'over-budget'):
            collect(Site([item(n) for n in range(1, MAX_JOBS + 2)]))
        with self.assertRaisesRegex(ValueError, 'more jobs than requested'):
            collect(Site([item(n) for n in range(1, 202)], cap=PAGE_SIZE + 1))

    def test_board_is_one_exact_host(self):
        for board in ('example', 'Careers.example.org', 'careers.example.org/jobs', 'https://careers.example.org', 'www.teamtailor.com', 'a..b', '', None):
            with self.subTest(board=board), self.assertRaises(ValueError):
                page_url({**ENTRY, 'board': board}, 0)

    def test_the_candidate_is_not_routed_anywhere(self):
        self.assertNotIn('teamtailor', PROVIDERS)
        with self.assertRaisesRegex(ValueError, 'unsupported provider'):
            feeds.collect_board(ENTRY, get_json=self.fail, get_text=self.fail)
        used = [p.name for p in Path(feeds.__file__).parent.rglob('*.py') if p.name != 'teamtailor.py' and 'collect_teamtailor' in p.read_text()]
        self.assertEqual(used, [])

    @unittest.skipUnless(importlib.util.find_spec('defusedxml'), 'install the provider-evaluation extra')
    def test_the_offline_probe_reads_the_same_pages_the_same_way(self):
        path = Path(__file__).resolve().parents[1] / 'docs/ontology/m6/teamtailor_rss_probe.py'
        spec = importlib.util.spec_from_file_location('teamtailor_rss_probe_check', path)
        probe = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(probe)
        site = Site([item(n) for n in range(1, 131)])
        jobs, stats, _ = collect(site)
        report = probe.audit([probe.SavedPage(n, feed(*site.items[n:n + 100]).encode()) for n in (0, 100)], HOST)
        self.assertEqual((report['unique_candidate_tokens'], report['terminal_short_page_observed'], [p['issues'] for p in report['pages']]), (len(jobs), True, [{}, {}]))
        self.assertEqual([p['sha256'] for p in report['pages']], [p['sha256'] for p in stats['coverage']['enumeration']['pages'][:2]])


if __name__ == '__main__':
    unittest.main()
