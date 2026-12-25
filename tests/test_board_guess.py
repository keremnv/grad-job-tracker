import threading
import unittest

from jobwatch.discovery.board_guess import board_keys, board_names
from jobwatch.discovery.employer_seeds import site
from jobwatch.discovery.focused_http import HostPacer
from jobwatch.postgres.acquisition_http import Response


class BoardGuessTests(unittest.TestCase):
    def test_names_come_from_the_name_then_the_website(self):
        self.assertEqual(board_names("The Acme & Sons' Labs Ltd", 'https://www.acme.ai/'), ['acmeandsonslabs', 'acme-and-sons-labs', 'acme', 'acmeai', 'acme.ai'])
        self.assertEqual(board_names('Acme', 'https://careers.acme.co.uk/x'), ['acme', 'acmeco', 'acme.co.uk'])
        self.assertEqual(board_names('Škoda', 'not a url'), ['skoda'])
        self.assertEqual(board_keys('Acme-Works Group (UK) Limited', 'https://acme.example/'), ['acmeworksgroupuk', 'acme', 'acmeexample', 'acmeworks'])

    def test_a_site_is_its_registered_domain_except_on_shared_hosting(self):
        for url, expected in (('https://corporate.acme.co.uk/x', 'acme.co.uk'), ('http://www.acme.com', 'acme.com'), ('https://acme.github.io/', 'acme.github.io'),
                              ('https://github.io/', None), ('https://www.acme.co.id', 'acme.co.id'), ('https://co.id', None), ('https://go.com', 'go.com'), ('https://notacme.com', 'notacme.com'), ('acme.com', None), (None, None)):
            self.assertEqual(site(url), expected, url)


class PacerTests(unittest.TestCase):
    def test_runs_share_one_delay_per_host_and_a_refusal_ends_it(self):
        now, sent, lock = [0.0], [], threading.Lock()

        class Inner:
            def fetch(self, url, **_):
                with lock:
                    sent.append((url, now[0]))
                now[0] += .25
                return Response(429 if url.endswith('/stop') else 200, {'headers': [], 'omitted_names': []}, b'', True, None)

        def sleep(seconds):
            now[0] += seconds
        pacer = HostPacer(Inner(), clock=lambda: now[0], sleep=sleep)
        get = lambda url, deadline=99: pacer.fetch(url, byte_limit=1, deadline=deadline)
        get('https://a.example/1'), get('https://b.example/1'), get('https://a.example/2')
        self.assertEqual([t for _, t in sent], [0, .25, 1.25])
        self.assertEqual(get('https://a.example/3', deadline=now[0] + .5).reason, 'time_limit')
        self.assertEqual(get('https://a.example/stop').status, 429)
        self.assertEqual((get('https://a.example/4').reason, len(sent)), ('host_refused', 4))
        self.assertEqual(get('https://b.example/2').status, 200)

    def test_a_lost_connection_stops_every_run(self):
        now, up, sent = [0.0], [True], []

        class Inner:
            def fetch(self, url, **_):
                sent.append(url)
                meta = {'headers': [], 'omitted_names': []}
                return Response(200, meta, b'', True, None) if up[0] and 'dead' not in url else Response(None, meta, None, False, 'transport_failure')
        pacer = HostPacer(Inner(), clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
        get = lambda host: pacer.fetch('https://' + host + '/', byte_limit=1, deadline=999).reason
        for host in ('www.dead.example', 'jobs.dead.example', 'careers.dead.example', 'a.dead.example', 'dead.example', 'dead2.example', 'fine.example'):
            get(host)  # one unreachable employer has several hosts and must not look like an outage
        self.assertEqual((pacer.offline, pacer.silent), (False, set()))
        up[0] = False
        for n in range(5):
            self.assertEqual(get(f'site{n}.example'), 'transport_failure')
        count = len(sent)
        self.assertEqual((pacer.offline, get('fine.example'), len(sent)), (True, 'connection_lost', count))

    def test_a_receipt_opened_in_a_turn_has_the_real_send_time(self):
        now = [0.0]

        class Inner:
            def fetch(self, url, **_):
                now[0] += .5
                return Response(200, {'headers': [], 'omitted_names': []}, b'', True, None)
        pacer = HostPacer(Inner(), clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
        opened = []
        for _ in range(2):
            with pacer.turn('https://a.example/', 99) as reason:
                self.assertIsNone(reason)
                opened.append(now[0])
                pacer.fetch('https://a.example/', byte_limit=1, deadline=99)
                now[0] += .1  # saving; the next delay starts after it
        self.assertEqual([round(t, 6) for t in opened], [0, 1.6])
        with pacer.turn('https://a.example/', now[0] + .5) as reason:
            self.assertEqual(reason, 'time_limit')
