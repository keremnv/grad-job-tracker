"""What each downloader keeps when a response goes wrong. Loopback only: a local server, no DNS, no outside address.

Stock Scrapy HTTP/1.1 handler with retries off and a 10,000 byte limit, against the runtime `PublicTransport` with the same limit.
"""
import gzip
import http.server
import json
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[5] / 'src'))
LIMIT, BODY = 10_000, b'x' * 30_000
CASES = ('ok', 'too_big', 'too_big_chunked', 'cut_short', 'gzip_unasked', 'stalls', 'redirect')


class Server(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def do_GET(self):
        case = self.path.split('?')[0].strip('/')
        body = {'ok': b'ok', 'gzip_unasked': gzip.compress(b'ok')}.get(case, BODY)
        self.send_response(302 if case.startswith('redirect') else 200)
        self.send_header('content-type', 'text/html')
        if case.startswith('redirect'):
            self.send_header('location', '/ok?reached=target')
            body = b''
        if case == 'gzip_unasked':
            self.send_header('content-encoding', 'gzip')
        if case == 'too_big_chunked':
            self.send_header('transfer-encoding', 'chunked')
            self.end_headers()
            for i in range(0, len(body), 5000):
                self.wfile.write(b'1388\r\n' + body[i:i + 5000] + b'\r\n')
            self.wfile.write(b'0\r\n\r\n')
            return
        self.send_header('content-length', str({'cut_short': 9000, 'stalls': 9000}.get(case, len(body))))
        self.send_header('connection', 'close')
        self.end_headers()
        self.wfile.write(body[:4000] if case in ('cut_short', 'stalls') else body)
        self.wfile.flush()
        if case == 'stalls':
            time.sleep(4)
        self.close_connection = True

    def log_message(self, *args):
        pass


def project(port):
    import httpx
    from jobwatch.discovery.focused_http import PublicTransport

    class Loopback(httpx.HTTPTransport):
        def handle_request(self, request):
            request.url = request.url.copy_with(scheme='http', host='127.0.0.1', port=port)
            return super().handle_request(request)
    dns = lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('8.8.8.8', 443))]
    out = {}
    for case in CASES:
        r = PublicTransport(dns, Loopback()).fetch('https://example.org/' + case, byte_limit=LIMIT, deadline=time.monotonic() + 2)
        out[case] = {'status': r.status, 'bytes_kept': len(r.body or b''), 'complete': r.complete, 'reason': r.reason, 'followed_redirect': False}
    return out


def stock(port):
    import scrapy
    from scrapy.crawler import CrawlerProcess
    out = {}

    class Spider(scrapy.Spider):
        name = 'loopback'

        async def start(self):
            for case in CASES:
                yield scrapy.Request(f'http://127.0.0.1:{port}/{case}', callback=self.done, errback=self.lost, cb_kwargs={'case': case})

        def done(self, response, case):
            out[case] = {'status': response.status, 'bytes_kept': len(response.body), 'complete': 'dataloss' not in response.flags, 'reason': None,
                         'followed_redirect': 'reached' in response.url}

        def lost(self, failure):
            out[failure.request.cb_kwargs['case']] = {'status': None, 'bytes_kept': 0, 'complete': False, 'reason': failure.type.__name__, 'followed_redirect': False}
    process = CrawlerProcess({'LOG_ENABLED': False, 'RETRY_ENABLED': False, 'DOWNLOAD_MAXSIZE': LIMIT, 'DOWNLOAD_TIMEOUT': 2, 'ROBOTSTXT_OBEY': False,
                              'DOWNLOAD_DELAY': 0, 'TELNETCONSOLE_ENABLED': False})
    process.crawl(Spider)
    process.start(install_signal_handlers=False)
    return {c: out.get(c) for c in CASES}


if __name__ == '__main__':
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(json.dumps({'project': project(server.server_port), 'stock_scrapy': stock(server.server_port)}, indent=1))
