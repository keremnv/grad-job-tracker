from email.message import Message
import unittest
from urllib.error import HTTPError, URLError

from jobwatch.feeds import FeedUnavailable, HTTPStatusError
from jobwatch.postgres.failures import REASONS, classify, host, host_refused, provider_refused


class FailureReasonTests(unittest.TestCase):
    def test_every_cause_maps_to_one_safe_code(self):
        challenge = Message()
        challenge['Cf-Mitigated'] = 'challenge'
        cases = [
            (HTTPError('https://x', 429, 'secret', Message(), None), 'rate_limited'),
            (HTTPError('https://x', 403, 'secret', challenge, None), 'challenged'),
            (HTTPStatusError(401), 'refused'), (HTTPStatusError(404), 'not_found'),
            (HTTPStatusError(503), 'server_error'), (HTTPStatusError(418), 'http_error'),
            (FeedUnavailable('secret', HTTPStatusError(429, challenge=True)), 'challenged'),
            (TimeoutError('secret'), 'timed_out'), (URLError(TimeoutError()), 'timed_out'),
            (URLError('secret'), 'network_error'), (ConnectionResetError('secret'), 'network_error'),
            (ValueError('secret'), 'invalid_response'), (KeyError('secret'), None),
        ]
        for exc, expected in cases:
            with self.subTest(exc=repr(exc)):
                self.assertEqual(classify(exc), expected)
                self.assertTrue(expected is None or expected in REASONS)

    def test_workday_boards_share_a_tenant_host_and_bad_boards_have_none(self):
        boards = [{'provider': 'workday', 'board': b, 'region': 'global'} for b in ('acme.wd3.One', 'acme.wd3.Two', 'bad')]
        first, second, bad = map(host, boards)
        self.assertEqual(first, second)
        self.assertIsNotNone(first)
        self.assertIsNone(bad)
        self.assertNotEqual(host({'provider': 'lever', 'board': 'a', 'region': 'eu'}),
                            host({'provider': 'lever', 'board': 'a', 'region': 'global'}))

    def test_only_a_workday_rate_limit_stops_the_whole_provider(self):
        self.assertTrue(provider_refused('workday', 'rate_limited'))
        self.assertFalse(provider_refused('workday', 'refused'))
        self.assertFalse(provider_refused('greenhouse', 'rate_limited'))

    def test_one_refused_board_does_not_stop_a_shared_provider(self):
        self.assertTrue(host_refused('greenhouse', 'rate_limited'))
        self.assertTrue(host_refused('ashby', 'challenged'))
        self.assertTrue(host_refused('workday', 'refused'))
        self.assertFalse(host_refused('greenhouse', 'refused'))
        for reason in ('not_found', 'timed_out', 'server_error', 'invalid_response', None):
            self.assertFalse(host_refused('workday', reason))


if __name__ == '__main__':
    unittest.main()
