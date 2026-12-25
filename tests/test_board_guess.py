import unittest

from jobwatch.discovery.board_guess import board_names, check, find_boards

SITE = 'https://www.acme.ai/'


def pages(found):
    calls = []

    def get(url, **_):
        calls.append(url)
        body = found.get(url)
        if isinstance(body, int):
            return body, b'', url
        return (404, b'<a href="https://help.example/">Help</a>', url) if body is None else (200, body.encode(), url)
    return get, calls


class BoardGuessTests(unittest.TestCase):
    def test_names_come_from_the_name_then_the_website(self):
        self.assertEqual(board_names("The Acme & Sons' Labs Ltd", SITE), ['acmeandsonslabs', 'acme-and-sons-labs', 'acme', 'acmeai', 'acme.ai'])
        self.assertEqual(board_names('Acme', 'https://careers.acme.co.uk/x'), ['acme', 'acmeco', 'acme.co.uk'])
        self.assertEqual(board_names('Škoda', 'not a url'), ['skoda'])

    def test_only_a_link_back_to_the_employer_confirms(self):
        url = 'https://jobs.ashbyhq.com/acme'
        for body, status in (('<a href="https://x.com/acme">X</a><a href="http://www.Acme.ai">Home</a>', 'same_site'), ('{"publicWebsite":"acme.ai"}', 'same_site'),
                             (r'{"publicWebsite":"https:\/\/acme.ai\/about"}', 'same_site'), ('{"publicWebsite":"https://careers.acme.ai"}', 'same_site'),
                             ('{"publicWebsite":"https://acme.com"}', 'other_site'), ('{"publicWebsite":"https://notacme.ai"}', 'other_site'),
                             ('<title>Acme AI jobs</title>', 'no_website'), (None, 'absent'), (403, 'unreadable'), (0, 'unreadable')):
            get, _ = pages({url: body})
            guess = check('ashby', 'acme', (SITE,), get_bytes=get)
            self.assertEqual(guess.status, status, body)
            if status == 'same_site':
                self.assertTrue(guess.quote and guess.quote in body)
        moved = check('ashby', 'acme', (SITE,), get_bytes=lambda url, **_: (200, b'{"publicWebsite":"https://acme.ai"}', 'https://jobs.ashbyhq.com/other'))
        self.assertEqual(moved.status, 'unreadable')

    def test_a_name_ending_in_x_is_not_the_site_x(self):
        for website, status in (('https://www.acmebox.com', 'same_site'), ('https://x.com/acmebox', 'no_website'), ('https://uk.linkedin.com/acmebox', 'no_website'),
                                ('https://www.glassdoor.co.uk/acmebox', 'no_website')):
            get, _ = pages({'https://jobs.ashbyhq.com/acmebox': f'{{"publicWebsite":"{website}"}}'})
            self.assertEqual(check('ashby', 'acmebox', ('https://www.acmebox.com/',), get_bytes=get).status, status, website)

    def test_another_company_with_the_same_name_does_not_stop_the_search(self):
        get, calls = pages({'https://jobs.ashbyhq.com/acme': '{"publicWebsite":"https://acme.com"}',
                            'https://jobs.ashbyhq.com/acmeai': '{"publicWebsite":"https://acme.ai"}', 'https://jobs.lever.co/acme': 429})
        out = find_boards('Acme', SITE, get_bytes=get)
        self.assertEqual([(g.provider, g.board, g.status) for g in out],
                         [('ashby', 'acme', 'other_site'), ('ashby', 'acmeai', 'same_site'), ('lever', 'acme', 'unreadable')])
        self.assertEqual(len(calls), 3)
        with self.assertRaises(ValueError):
            find_boards('Acme', '', get_bytes=get)
