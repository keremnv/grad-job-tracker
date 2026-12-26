"""Identity evidence rules carried over from the November branch (c522d8a), on the current checker. Fixtures only."""
from datetime import datetime, timezone
import unittest

from jobwatch.discovery.board_addresses import from_any_url
from jobwatch.discovery.directory_discovery import DiscoveryRateLimitError, _is_candidate_official_website, verify_board_identity
from jobwatch.discovery.employer_seeds import name_fits_website, same_website
from jobwatch.postgres.identity_history import next_state

GREENHOUSE = 'https://job-boards.greenhouse.io/'
ASHBY = 'https://jobs.ashbyhq.com/'


def web(pages):
    """url -> html, status code, or (final url, html) for a followed redirect."""
    def get(url, **_):
        page = pages.get(url, 404)
        if isinstance(page, int):
            return page, b'', url
        final, html = page if isinstance(page, tuple) else (url, page)
        return 200, html.encode(), final
    return get


def check(provider, board, pages, **kw):
    r = verify_board_identity(provider, board, get_bytes=web(pages), **kw)
    return r.status, r.outcome, r.reason


class EvidenceRules(unittest.TestCase):
    def test_greenhouse_redirect_needs_a_link_back(self):
        board, careers = GREENHOUSE + 'examplecapital', 'https://www.example-capital.com/opportunities'
        embed = '<script src="https://boards.greenhouse.io/embed/job_board/js?for=examplecapital"></script>'
        self.assertEqual(check('greenhouse', 'examplecapital', {board: (careers, embed), careers: embed}),
                         ('verified_official_link', 'verified', 'board_referenced'))
        self.assertEqual(check('greenhouse', 'examplecapital', {board: (careers, '<div>'), careers: '<div id="root">'}),
                         ('hosted_link_only', 'not_corroborated', 'careers_not_corroborated'))
        # Only Greenhouse offers this redirect; elsewhere a board that leads away from the service proves nothing.
        self.assertEqual(check('ashby', 'example', {ASHBY + 'example': ('https://example.org/', 'x')}),
                         ('unverified_js_or_blocked', 'not_corroborated', 'no_declared_website'))

    def test_official_page_that_redirects_to_the_board_is_reported_but_not_proof(self):
        pages = {ASHBY + 'example': '{"publicWebsite":"https://example.org/"}', 'https://example.org/': '<p>Home</p>'}
        exact = {**pages, 'https://example.org/careers': (ASHBY + 'example', '<a href="' + ASHBY + 'example">x</a>')}
        self.assertEqual(check('ashby', 'example', exact), ('hosted_link_only', 'not_corroborated', 'official_redirect_to_board'))
        other = {**pages, 'https://example.org/careers': (ASHBY + 'example-holdings', 'x')}
        self.assertEqual(check('ashby', 'example', other)[2], 'careers_not_corroborated')

    def test_link_back_from_a_website_with_another_name(self):
        pages = {GREENHOUSE + 'platformsh': '<a href="https://developer.upsun.example/">Home</a>',
                 'https://developer.upsun.example/': f'<a href="{GREENHOUSE}platformsh">Jobs</a>'}
        self.assertEqual(check('greenhouse', 'platformsh', pages, company_hint='platformsh'), ('domain_mismatch', 'ambiguous', 'domain_name_mismatch'))
        self.assertEqual(check('greenhouse', 'platformsh', pages, known_websites=('https://upsun.example/careers',))[0], 'verified_official_link')
        self.assertEqual(check('greenhouse', 'platformsh', pages, known_websites=('https://another.example/',))[0], 'domain_mismatch')

    def test_first_link_is_not_always_the_employer(self):
        html = ('<a href="https://www.inc.com/best-workplaces">Award</a><a href="https://partner.example/">Partner</a>'
                '<a href="http://www.acmelabs.example">Home</a>')
        pages = {GREENHOUSE + 'acmelabs': html, 'https://www.acmelabs.example': f'<a href="{GREENHOUSE}acmelabs">Jobs</a>'}
        self.assertEqual(check('greenhouse', 'acmelabs', pages)[0], 'verified_official_link')
        self.assertFalse(_is_candidate_official_website('https://www.inc.com/best-workplaces'))
        self.assertTrue(_is_candidate_official_website('https://netflix.com/'))  # not x.com

    def test_silence_refusal_and_absence_are_different(self):
        pages = {ASHBY + 'example': '{"publicWebsite":"https://example.org/jobs"}'}
        for status, outcome in ((0, 'transient_error'), (503, 'transient_error'), (403, 'blocked'), (404, 'not_corroborated')):
            self.assertEqual(check('ashby', 'example', {**pages, 'https://example.org/jobs': status})[1], outcome)
            self.assertEqual(check('ashby', 'example', {ASHBY + 'example': status})[1], outcome)
        with self.assertRaises(DiscoveryRateLimitError):
            check('ashby', 'example', {**pages, 'https://example.org/jobs': 429})

    def test_same_website(self):
        yes = (('https://example.org/', 'https://www.example.org/jobs'), ('https://example.org', 'https://careers.example.org/x'),
               ('https://careers.example.co.uk', 'https://example.co.uk/'))
        no = (('https://example.org', 'https://example.net'), ('https://notexample.org', 'https://example.org'),
              ('https://one.github.io', 'https://two.github.io'), ('https://github.io', 'https://one.github.io'),
              ('https://one.onrender.com', 'https://two.onrender.com'),  # a hosting service that no list here knows
              ('https://jobs.example.org', 'https://careers.example.org'), ('https://example.org', None), ('', ''))
        for pairs, expected in ((yes, True), (no, False)):
            for a, b in pairs:
                self.assertEqual((same_website(a, b), same_website(b, a)), (expected, expected), (a, b))

    def test_name_fits_website(self):
        for fits, website, board, name in ((True, 'https://www.example-capital.com', 'examplecapital', ''), (True, 'https://acme.example', 'acmejobs', ''),
                (True, 'https://upsun.example', 'platformsh', 'Upsun'), (True, 'https://sevenrooms.example', '7rooms', 'SevenRooms'),
                (False, 'https://upsun.example', 'platformsh', 'platformsh'), (False, 'https://partners.example', 'acme', 'Acme Partners'),
                (False, 'https://ab.example', 'ab', 'AB')):
            self.assertEqual(name_fits_website(website, board, name), fits, (website, board, name))

    def test_any_board_address(self):
        self.assertEqual(from_any_url(ASHBY + 'Example').key, 'ashby:example')
        self.assertEqual(from_any_url('https://acme.wd3.myworkdayjobs.com/en-GB/Graduate').provider, 'workday')
        self.assertIsNone(from_any_url('https://example.org/careers'))


class RetryRules(unittest.TestCase):
    NOW = datetime(2026, 12, 26, tzinfo=timezone.utc)

    def series(self, outcome, n, *, was_verified=False, declared=True):
        streak, seen = 0, []
        for _ in range(n):
            streak, again, ask = next_state(outcome, streak, self.NOW, was_verified=was_verified, declared=declared)
            seen.append(((again - self.NOW).days if again else None, ask))
        return seen

    def test_unproven_boards_back_off_and_then_reach_the_owner(self):
        self.assertEqual(self.series('not_corroborated', 3), [(14, False), (30, False), (None, True)])
        self.assertEqual(self.series('blocked', 3), [(14, False), (30, False), (None, True)])
        self.assertEqual(self.series('not_corroborated', 3, declared=False)[-1], (None, False))  # nothing to judge: exhausted
        self.assertEqual(self.series('transient_error', 4), [(1, False), (3, False), (7, False), (None, False)])
        self.assertEqual(self.series('ambiguous', 1), [(None, True)])

    def test_proven_boards_are_never_downgraded_but_do_not_age_silently(self):
        self.assertEqual(self.series('verified', 2), [(90, False), (90, False)])
        self.assertEqual(self.series('not_corroborated', 5, was_verified=True), [(14, False), (30, False), (60, True), (60, False), (60, False)])
        self.assertEqual(self.series('ambiguous', 1, was_verified=True), [(90, True)])


if __name__ == '__main__':
    unittest.main()
