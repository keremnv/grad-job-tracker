"""Bounded HTTPX acquisition for the opt-in Greenhouse slice.

No discovery, redirect traversal, arbitrary URIs, browser, or production scheduler.
The transport preserves application-level bytes, not HTTP transfer framing.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
import re
import time

from jobwatch import feeds

POLICY = 'greenhouse-httpx-identity-v1'
REQUEST_LIMIT = 2  # only a rejected 304 permits a second unconditional request
BYTE_LIMIT = 16 * 1024 * 1024  # cumulative retained encoded bytes / run
TIME_LIMIT_MS = 60_000
HEADERS = {
    'accept': 'application/json',
    'accept-encoding': 'identity',
    'user-agent': 'PersonalGradJobWatch/0.1 (public job-board feeds; no applications)',
}
SAFE_RESPONSE_HEADERS = frozenset({
    'content-type', 'content-encoding', 'content-length', 'etag',
    'last-modified', 'vary', 'date', 'cache-control', 'retry-after',
})
STRONG_ETAG = re.compile(r'"[\x21\x23-\x7e]*"\Z')


class CaptureError(ValueError):
    """Safe, internal diagnostic (never remote text)."""


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True)


def key(*parts):
    return sha256(canonical(parts).encode()).hexdigest()


def endpoint(entry):
    board = entry['board']
    if (entry['provider'] != 'greenhouse' or not isinstance(board, str)
            or not feeds.BOARD.fullmatch(board) or entry['region'] not in ('global', 'eu')):
        raise CaptureError('unsupported_acquisition_scope')
    return f'https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true'


def scope(entry, request_version):
    return canonical({'endpoint': endpoint(entry), 'provider': entry['provider'],
                      'board': entry['board'], 'region': entry['region'],
                      'contract': request_version})


def variant(uri):
    return key(POLICY, uri, HEADERS)


def safe_headers(headers):
    """Retain bounded allowlisted values and explicitly mark omitted names."""
    values, omitted = [], set()
    for name, value in headers:
        name = name.lower()
        if name in SAFE_RESPONSE_HEADERS and len(value) <= 2048 and '\x00' not in value:
            values.append((name, value))
        else:
            omitted.add(name)
    # Header names themselves must be valid tokens; no untrusted values.
    return {'headers': values, 'omitted_names': sorted(omitted)}


def single(meta, name):
    values = [v for k, v in meta['headers'] if k == name]
    if len(values) > 1 or name in meta['omitted_names']:
        raise CaptureError('ambiguous_response_header')
    return values[0] if values else None


def cacheable(meta):
    try:
        tag = single(meta, 'etag')
        vary = single(meta, 'vary') or ''
        return bool(tag and STRONG_ETAG.fullmatch(tag)
                    and all(v.strip().lower() in HEADERS for v in vary.split(',') if v.strip()))
    except CaptureError:
        return False


@dataclass(frozen=True)
class Response:
    status: int | None
    metadata: dict
    body: bytes | None
    complete: bool
    reason: str | None
    received_bytes: int | None = None

    @property
    def nbytes(self):
        return self.received_bytes if self.received_bytes is not None else len(self.body or b'')


def receive(client, uri, headers, *, byte_limit, deadline):
    """Always retain bounded partial bytes after headers or a sanitized failure."""
    status, meta, data = None, {'headers': [], 'omitted_names': []}, bytearray()
    received = 0
    try:
        # The caller creates a fresh, no-redirect, no-environment client.
        # Clear response cookies so conditional fallback never acquires a new variant.
        client.cookies.clear()
        with client.stream('GET', uri, headers=headers) as response:
            status = response.status_code
            meta = safe_headers(response.headers.multi_items())
            if time.monotonic() >= deadline:
                return Response(status, meta, bytes(data), False, 'time_limit', received)
            for chunk in response.iter_raw():
                received += len(chunk)
                remaining = byte_limit - len(data)
                data.extend(chunk[:remaining])
                if len(chunk) > remaining:
                    return Response(status, meta, bytes(data), False, 'byte_limit', received)
                if time.monotonic() >= deadline:
                    return Response(status, meta, bytes(data), False, 'time_limit', received)
            length = single(meta, 'content-length')
            if status != 304 and length is not None and (not length.isascii()
                    or not length.isdecimal() or int(length) != len(data)):
                return Response(status, meta, bytes(data), False, 'length_mismatch', received)
            if status == 304 and data:
                return Response(status, meta, bytes(data), False, 'unexpected_304_body', received)
            return Response(status, meta, bytes(data), True, None, received)
    except CaptureError as exc:
        return Response(status, meta, bytes(data) if status is not None else None, False, str(exc), received)
    except Exception:
        # HTTPX/transport errors may contain URLs or response data. Never persist them.
        return Response(status, meta, bytes(data) if status is not None else None, False, 'transport_failure', received)


def _pairs(items):
    result = dict(items)
    if len(result) != len(items):
        raise CaptureError('duplicate_json_key')
    return result


def _constant(_):
    raise CaptureError('nonfinite_json_number')


def parse(response):
    if not response.complete or response.status != 200 or response.body is None:
        error = CaptureError('unusable_http_response')
        # Keep the status or our own transport code, so the run can record why it failed.
        error.status, error.transport = response.status, response.reason
        raise error
    coding = (single(response.metadata, 'content-encoding') or 'identity').strip().lower()
    # Identity is also the decoded byte budget. Compressed unsolicited bodies
    # are retained verbatim but not interpreted; no decompression bomb risk.
    if coding != 'identity':
        raise CaptureError('unsupported_content_encoding')
    typ = (single(response.metadata, 'content-type') or '').split(';')[0].strip().lower()
    if typ != 'application/json':
        raise CaptureError('unexpected_media_type')
    try:
        return json.loads(response.body.decode('utf-8'), object_pairs_hook=_pairs, parse_constant=_constant)
    except (UnicodeError, ValueError, RecursionError):
        raise CaptureError('invalid_json') from None


def matching_304(response, prior):
    """Conservative revalidation, not an empty new successful body."""
    if response.status != 304 or not response.complete or response.body != b'' or prior is None:
        return False
    try:
        old = prior.metadata
        if not cacheable(old) or single(response.metadata, 'etag') != single(old, 'etag'):
            return False
        for header in ('vary', 'content-type', 'content-encoding'):
            value = single(response.metadata, header)
            if value is not None and value != single(old, header):
                return False
        # Omitted/ambiguous metadata must not enable a revalidation.
        return True
    except CaptureError:
        return False


def acquire(store, uri, *, transport=None, byte_limit=BYTE_LIMIT):
    """Return validated JSON and final receipt from a persist-before-parse store.

    Each reservation commits before dispatch. Only an incompatible 304 earns
    one unconditional retry. A new process/run is needed for other failures.
    """
    import httpx
    if type(byte_limit) is not int or not 0 < byte_limit <= BYTE_LIMIT:
        raise ValueError('invalid byte limit')
    deadline = time.monotonic() + TIME_LIMIT_MS / 1000
    prior = store.prior()
    headers = dict(HEADERS)
    if prior and cacheable(prior.metadata):
        headers['if-none-match'] = single(prior.metadata, 'etag')
    else:
        prior = None
    with httpx.Client(transport=transport, trust_env=False, follow_redirects=False,
                      timeout=httpx.Timeout(10.0), headers=HEADERS) as client:
        for _ in range(REQUEST_LIMIT):
            if byte_limit <= 0 or time.monotonic() >= deadline:
                raise CaptureError('acquisition_budget_exhausted')
            attempt = store.reserve(headers)
            response = receive(client, uri, headers, byte_limit=byte_limit, deadline=deadline)
            byte_limit -= response.nbytes
            accepted = matching_304(response, prior)
            receipt = store.record(attempt, response, prior if accepted else None)
            if accepted:
                return parse(Response(200, prior.metadata, prior.body, True, None)), receipt
            if response.status == 304:
                prior = None
                headers = dict(HEADERS)
                continue
            return parse(response), receipt
    raise CaptureError('unresolved_revalidation')
