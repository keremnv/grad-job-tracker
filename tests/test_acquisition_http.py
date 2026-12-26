"""Run without database or network: actual HTTPX MockTransport and byte streams."""
import json
import unittest
from types import SimpleNamespace

try:
    import httpx
except ImportError:
    httpx = None

from jobwatch.postgres import acquisition_http as h

URI = 'https://boards-api.greenhouse.io/v1/boards/test/jobs?content=true'
BODY = b'{  "jobs": [], "meta": {"total":0} }\n'
META = {'headers':[('content-type','application/json'),('etag','"v1"')],'omitted_names':[]}


class MemoryStore:
    def __init__(self, prior=None):
        self.cached=prior
        self.reservations=[]
        self.records=[]
    def prior(self):
        return self.cached
    def reserve(self, headers):
        self.reservations.append(dict(headers))
        return len(self.reservations)
    def record(self, attempt, response, prior):
        self.records.append((attempt,response,prior))
        return attempt


@unittest.skipUnless(httpx, 'Install .[acquisition] for HTTPX tests')
class AcquisitionHTTPTests(unittest.TestCase):
    def response(self, status=200, body=BODY, headers=None):
        return httpx.Response(status,headers=headers if headers is not None else META['headers'],
                              stream=httpx.ByteStream(body))

    def run_capture(self, store, replies, **kwargs):
        def handler(request):
            self.assertEqual(str(request.url),URI)
            self.assertEqual(request.method,'GET')
            self.assertEqual(request.headers['accept-encoding'],'identity')
            self.assertNotIn('cookie',request.headers)
            self.assertNotIn('authorization',request.headers)
            self.assertEqual(len(store.reservations),len(store.records)+1)
            return replies.pop(0)(request)
        return h.acquire(store,URI,transport=httpx.MockTransport(handler),**kwargs)

    def test_original_bytes_and_header_redaction(self):
        store=MemoryStore()
        value, receipt=self.run_capture(store,[lambda _:self.response(headers=META['headers']+
            [('set-cookie','secret=secret'),('x-api-key','private')])])
        self.assertEqual(value,{'jobs':[],'meta':{'total':0}})
        self.assertEqual(receipt,1)
        response=store.records[0][1]
        self.assertEqual(response.body,BODY)
        self.assertTrue(response.complete)
        self.assertEqual(response.metadata['omitted_names'],['set-cookie','x-api-key'])
        self.assertNotIn('secret',json.dumps(response.metadata))

    def test_valid_304_uses_earlier_bytes(self):
        prior=SimpleNamespace(metadata=META,body=BODY)
        store=MemoryStore(prior)
        def reply(req):
            self.assertEqual(req.headers['if-none-match'],'"v1"')
            return self.response(304,b'',[('etag','"v1"'),('content-length','99')])
        value,_=self.run_capture(store,[reply])
        self.assertEqual(value['meta']['total'],0)
        self.assertIs(store.records[0][2],prior)
        self.assertEqual(store.records[0][1].body,b'')

    def test_incompatible_304_retries_without_validator(self):
        store=MemoryStore(SimpleNamespace(metadata=META,body=BODY))
        def second(req):
            self.assertNotIn('if-none-match',req.headers)
            return self.response()
        self.run_capture(store,[lambda _:self.response(304,b'',[('etag','"other"')]),second])
        self.assertEqual(len(store.records),2)
        self.assertIsNone(store.records[0][2])

    def test_unusable_304_has_hard_request_cap(self):
        store=MemoryStore()
        with self.assertRaises(h.CaptureError):
            self.run_capture(store,[lambda _:self.response(304,b'')]*2)
        self.assertEqual(len(store.records),2)

    def test_encoded_byte_cap_and_partial(self):
        store=MemoryStore()
        with self.assertRaises(h.CaptureError):
            self.run_capture(store,[lambda _:self.response()],byte_limit=5)
        record=store.records[0][1]
        self.assertEqual(record.body,BODY[:5])
        self.assertEqual(record.nbytes,len(BODY))
        self.assertFalse(record.complete)
        self.assertEqual(record.reason,'byte_limit')

    def test_partial_stream_retains_bytes(self):
        class Broken(httpx.SyncByteStream):
            def __iter__(self):
                yield b'{"jobs":'
                raise httpx.ReadError('secret')
        store=MemoryStore()
        with self.assertRaises(h.CaptureError):
            self.run_capture(store,[lambda _:httpx.Response(200,headers=META['headers'],stream=Broken())])
        self.assertEqual(store.records[0][1].body,b'{"jobs":')
        self.assertEqual(store.records[0][1].reason,'transport_failure')

    def test_bad_content_never_returned(self):
        cases=[(200,b'{"jobs":[],"jobs":[]}',META['headers']),
               (200,b'{"x":NaN}',META['headers']),
               (200,b'{}',[('content-type','text/html')]),
               (200,b'not gzip',META['headers']+[('content-encoding','gzip')]),
               (200,b'{}',META['headers']+[('content-length','100')]),
               (302,b'',[('location','https://other.example')] ),(429,b'limited',META['headers'])]
        for status,body,headers in cases:
            with self.subTest(status=status,body=body):
                store=MemoryStore()
                with self.assertRaises(h.CaptureError):
                    self.run_capture(store,[lambda _:self.response(status,body,headers)])
                self.assertEqual(len(store.records),1)
                self.assertIsNotNone(store.records[0][1].body)
    def test_weak_or_uncontrolled_vary_not_conditionally_requested(self):
        for headers in [[('etag','W/"v1"')],[('etag','"v1"'),('vary','cookie')]]:
            store=MemoryStore(SimpleNamespace(metadata={'headers':headers,'omitted_names':[]},body=BODY))
            self.run_capture(store,[lambda req:(self.assertNotIn('if-none-match',req.headers),self.response())[1]])

    def test_resource_scope_is_fixed(self):
        for board in ['../x','x?token=secret','https://evil.example']:
            with self.assertRaises(h.CaptureError):
                h.endpoint({'provider':'greenhouse','board':board,'region':'global'})
        self.assertEqual(h.endpoint({'provider':'greenhouse','board':'test','region':'global'}),URI)


if __name__=='__main__':
    unittest.main()
