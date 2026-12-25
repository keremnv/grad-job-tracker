import unittest

from jobwatch.discovery.board_addresses import from_url, from_registration
from jobwatch.discovery.directory_discovery import _html_corroborates_board, verify_board_identity


class AddressTests(unittest.TestCase):
    def test_older_and_part_company_addresses(self):
        self.assertEqual(from_url('smartrecruiters', 'https://careers.smartrecruiters.com/AcmeResorts/north-coast').board, 'AcmeResorts')
        for provider, url in (('smartrecruiters', 'https://jobs.smartrecruiters.com/AcmeResorts/north-coast'), ('smartrecruiters', 'https://careers.smartrecruiters.com/a/b/c'),
                              ('workable', 'https://www.workable.com/jobs/about'), ('workable', 'https://help.workable.com/hc/en-us'), ('workable', 'https://acme.workable.com/'),
                              ('workable', 'https://a.b.workable.com/jobs/1')):
            self.assertIsNone(from_url(provider, url), url)

    def test_exact_provider_scope(self):
        examples = [
            ('greenhouse', 'https://job-boards.eu.greenhouse.io/acme/jobs/123', 'acme', 'eu'),
            ('ashby', 'https://jobs.ashbyhq.com/acme/abcd-1234', 'acme', 'global'),
            ('lever', 'https://jobs.eu.lever.co/acme/abcd-1234/apply', 'acme', 'eu'),
            ('workable', 'https://apply.workable.com/acme/j/1AB23/', 'acme', 'global'),
            ('workable', 'https://acme-ltd.workable.com/jobs/6289', 'acme-ltd', 'global'),
            ('workable', 'https://acme-ltd.workable.com/jobs/6289/candidates/new', 'acme-ltd', 'global'),
            ('workday', 'https://acme.wd3.myworkdayjobs.com/en-US/Graduate/job/London/Role_123-1', 'acme.wd3.Graduate', 'global'),
            ('smartrecruiters', 'https://jobs.smartrecruiters.com/Acme/123-Role', 'Acme', 'global'),
        ]
        for provider, url, board, region in examples:
            with self.subTest(provider=provider):
                result = from_url(provider, url, posting=True)
                self.assertEqual((result.board, result.region), (board, region))
                self.assertIsNone(from_url(provider, url.replace('https://','https://evil.example/'), posting=True))

    def test_no_name_guess_or_ambiguous_region(self):
        self.assertIsNone(from_registration({'provider_hint': 'greenhouse', 'board_hint': 'acme'}))
        self.assertIsNone(from_registration({'provider_hint': 'lever', 'board_hint': 'acme'}))
        self.assertIsNone(from_registration({'provider_hint': 'workable', 'posting_url': 'https://apply.workable.com/j/ABC123'}))
        self.assertIsNone(from_registration({'provider_hint': 'workday', 'board_hint': 'acme'}))
        self.assertIsNone(from_registration({'provider_hint': 'ashby', 'posting_url': 'https://evil.example/acme/123',
                                             'board_hint': 'acme'}))

    def test_exact_corroboration_not_prefix_or_embedded_string(self):
        for bad in ('https://jobs.ashbyhq.com/acme-other', 'https://evil.example/jobs.ashbyhq.com/acme',
                    'https://jobs.ashbyhq.com.evil.example/acme'):
            self.assertIsNone(_html_corroborates_board(f'<a href="{bad}">Jobs</a>', 'ashby','acme'))
        self.assertIsNone(_html_corroborates_board('<a href="https://jobs.eu.lever.co/acme">Jobs</a>', 'lever', 'acme'))
        self.assertIsNotNone(_html_corroborates_board('<a href="https://jobs.eu.lever.co/acme">Jobs</a>', 'lever', 'acme', region='eu'))

    def test_redirect_to_ats_is_not_independent_corroboration(self):
        def get(url, **kwargs):
            return 200, b'<a href="https://jobs.ashbyhq.com/acme">Jobs</a>', 'https://jobs.ashbyhq.com/acme'
        result = verify_board_identity('ashby', 'acme', hosted_website='https://acme.example', get_bytes=get)
        self.assertNotEqual(result.status, 'verified_official_link')
