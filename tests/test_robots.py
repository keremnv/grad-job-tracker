import random
import re
import unittest

from jobwatch.discovery.robots import Robots

AGENT = 'PersonalGradJobWatch'


class RobotsTests(unittest.TestCase):
    def allowed(self, text, path='/careers'):
        return Robots(text, AGENT).allowed(path)

    def test_rules_the_standard_library_parser_missed(self):
        for name, text in {
                'blank line before rules': 'User-agent: *\n\nDisallow: /careers',
                'blank line between rules': 'User-agent: *\nDisallow: /x\n\nDisallow: /careers',
                'second default group': 'User-agent: *\nDisallow: /x\n\nUser-agent: *\nDisallow: /careers',
                'own group with version': 'User-agent: PersonalGradJobWatch/0.2\nDisallow: /careers',
                'own group after default': 'User-agent: *\nDisallow:\n\nuser-agent: personalgradjobwatch\n\nDISALLOW : /careers',
                'shared group': 'User-agent: other\nUser-agent: * # everyone\nSitemap: https://e.org/s.xml\nDisallow: /careers # no',
                'old line endings': 'User-agent: *\rDisallow: /careers'}.items():
            with self.subTest(name):
                self.assertFalse(self.allowed(text))
                self.assertTrue(self.allowed(text, '/about'))

    def test_specific_group_replaces_default(self):
        text = f'User-agent: *\nDisallow: /\n\nUser-agent: {AGENT}\nDisallow: /private\n\nUser-agent: {AGENT}\nDisallow: /careers/x'
        self.assertTrue(self.allowed(text))
        self.assertFalse(self.allowed(text, '/private/a'))
        self.assertFalse(self.allowed(text, '/careers/x'))
        # A partial name is another crawler, not this one.
        self.assertTrue(self.allowed('User-agent: Personal\nDisallow: /'))

    def test_longest_match_wildcards_and_escapes(self):
        text = 'User-agent: *\nDisallow: /\nAllow: /careers\nDisallow: /careers/*?\nDisallow: /*.pdf$\nAllow: /careers/%7Ejo'
        for path, want in (('/', False), ('/careers', True), ('/careers/a', True), ('/careers/a?b=1', False), ('/a.pdf', False),
                           ('/careers/~jo', True)):
            self.assertEqual(self.allowed(text, path), want, path)
        self.assertTrue(self.allowed('User-agent: *\nDisallow: /careers\nAllow: /careers'))
        self.assertFalse(self.allowed('User-agent: *\nDisallow: /caf%c3%a9', '/café/x'))
        self.assertTrue(self.allowed('User-agent: *\nDisallow: /*.pdf$', '/a.pdf?x'))
        self.assertTrue(self.allowed('Disallow: /'))  # belongs to no group
        self.assertTrue(self.allowed(''))

    def test_delays(self):
        r = Robots('User-agent: *\nCrawl-delay: 2\nCrawl-delay: 7.5\nCrawl-delay: soon', AGENT)
        self.assertEqual((r.crawl_delay, r.request_rate), (7.5, False))
        self.assertTrue(Robots('User-agent: *\nRequest-rate: 1/5', AGENT).request_rate)

    def test_matching_agrees_with_regular_expressions(self):
        rng = random.Random(6)
        for _ in range(4000):
            rules = [(rng.random() < .5, '/' + ''.join(rng.choice('ab/*') for _ in range(rng.randrange(6))) + rng.choice(['', '', '$']))
                     for _ in range(rng.randrange(1, 5))]
            path = '/' + ''.join(rng.choice('ab/') for _ in range(rng.randrange(7)))
            text = 'User-agent: *\n' + '\n'.join(('Allow: ' if a else 'Disallow: ') + p for a, p in rules)
            hits = [(len(p), a) for a, p in rules
                    if re.match(re.escape(p.removesuffix('$')).replace(r'\*', '.*') + (r'\Z' if p.endswith('$') else ''), path)]
            self.assertEqual(self.allowed(text, path), max(hits)[1] if hits else True, (text, path))


if __name__ == '__main__':
    unittest.main()
