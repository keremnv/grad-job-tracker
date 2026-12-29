"""Offline WARC 1.1 interchange probe using synthetic recruitment responses.
Requires warcio (tested at 1.8.2, commit 65a4f78).
"""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import gzip
import json
import uuid
import zlib

from warcio import ArchiveIterator, StatusAndHeaders, WARCWriter
from warcio.exceptions import ArchiveLoadFailed

URI = "https://careers.example.invalid/programme"
PREFIX = "http://netpreserve.org/warc/1.1/revisit/"
HTML = b"<html><h1>Graduate programme</h1><p>Applications open in September.</p></html>"
COMPRESSED = gzip.compress(HTML, mtime=0)
CHANGED = HTML.replace(b"September", b"October")
HEADERS = [("Content-Type", "text/html; charset=utf-8"),
           ("Content-Encoding", "gzip"), ("ETag", '"v1"'),
           ("X-Example", "one"), ("X-Example", "two"),
           ("Content-Length", str(len(COMPRESSED)))]

def identifier(n):
    return "<urn:uuid:" + str(uuid.UUID(int=n)) + ">"

def capture_headers(n):
    return {"WARC-Record-ID": identifier(n), "WARC-Date": f"2026-12-21T12:{n:02d}:00Z"}

def build(with_revisits):
    out = BytesIO()
    writer = WARCWriter(out, gzip=True, warc_version="WARC/1.1")
    base_id = identifier(2)
    previous = None
    for i in range(4):
        n = 2 * i + 2
        h = capture_headers(n)
        request_headers = [("Host", "careers.example.invalid"), ("Accept-Encoding", "gzip")]
        if i == 2:
            request_headers.append(("If-None-Match", '"v1"'))
        req = writer.create_warc_record(
            URI, "request", warc_headers_dict=capture_headers(n-1),
            http_headers=StatusAndHeaders("GET /programme HTTP/1.1", request_headers,
                                           is_http_request=True))
        if i == 0 or i == 1:
            http_headers = StatusAndHeaders("200 OK", list(HEADERS), protocol="HTTP/1.1")
            if i == 1 and with_revisits:
                h["WARC-Refers-To"] = base_id
                h["WARC-Truncated"] = "length"
                resp = writer.create_revisit_record(
                    URI, previous["digest"], URI, previous["date"], http_headers=http_headers,
                    warc_headers_dict=h)
            else:
                resp = writer.create_warc_record(
                    URI, "response", payload=BytesIO(COMPRESSED), length=len(COMPRESSED),
                    http_headers=http_headers, warc_headers_dict=h)
        elif i == 2:
            h.update({"WARC-Refers-To": base_id, "WARC-Refers-To-Target-URI": URI,
                      "WARC-Refers-To-Date": previous["date"],
                      "WARC-Profile": PREFIX + "server-not-modified"})
            resp = writer.create_warc_record(
                URI, "revisit", http_headers=StatusAndHeaders(
                    "304 Not Modified", [("ETag", '"v1"')], protocol="HTTP/1.1"),
                warc_headers_dict=h)
        else:
            http_headers = StatusAndHeaders("200 OK",
                [("Content-Type", "text/html"), ("ETag", '"v2"'),
                 ("Content-Length", str(len(CHANGED)))], protocol="HTTP/1.1")
            resp = writer.create_warc_record(
                URI, "response", payload=BytesIO(CHANGED), length=len(CHANGED),
                http_headers=http_headers, warc_headers_dict=h)
        writer.write_request_response_pair(req, resp)
        if i == 0:
            previous = {"digest": resp.rec_headers.get_header("WARC-Payload-Digest"),
                        "date": resp.rec_headers.get_header("WARC-Date")}
    return out.getvalue()

def read(blob):
    iterator = ArchiveIterator(BytesIO(blob), check_digests="raise")
    result = {}
    for rec in iterator:
        raw = rec.raw_stream.read()
        offset, length = iterator.get_record_offset(), iterator.get_record_length()
        rid = rec.rec_headers.get_header("WARC-Record-ID")
        result[rid] = {
            "type": rec.rec_type,
            "status": rec.http_headers.statusline if rec.http_headers else None,
            "headers": rec.http_headers.headers if rec.http_headers else [],
            "raw": raw,
            "ref": rec.rec_headers.get_header("WARC-Refers-To"),
            "concurrent": rec.rec_headers.get_header("WARC-Concurrent-To"),
            "profile": rec.rec_headers.get_header("WARC-Profile"),
            "payload_digest": rec.rec_headers.get_header("WARC-Payload-Digest"),
            "offset": offset,
            "length": length,
        }
    return result

def resolve(records, rid, visited=None):
    # A real resolver additionally validates the target scope, profile, dates,
    # validators, and digest; the fixture only admits the two standard profiles.
    visited = set() if visited is None else visited
    if rid in visited:
        raise ValueError("cyclic reference")
    visited.add(rid)
    row = records[rid]
    if row["type"] == "response":
        return row["raw"]
    if row["type"] != "revisit" or row["profile"] not in (
        PREFIX + "identical-payload-digest", PREFIX + "server-not-modified"):
        raise ValueError("unsupported reference")
    target = records[row["ref"]]
    if row["profile"].endswith("identical-payload-digest"):
        assert row["payload_digest"] == target["payload_digest"]
    return resolve(records, row["ref"], visited)

def main():
    complete = build(False)
    dedup = build(True)
    records = read(dedup)
    assert len(records) == 8
    assert Counter(r["type"] for r in records.values()) == {
        "request": 4, "response": 2, "revisit": 2}
    assert records[identifier(2)]["raw"] == COMPRESSED
    assert records[identifier(2)]["headers"] == HEADERS
    assert records[identifier(4)]["status"] == "200 OK"
    assert records[identifier(6)]["status"] == "304 Not Modified"
    assert records[identifier(5)]["concurrent"] == identifier(6)
    assert ("If-None-Match", '"v1"') in records[identifier(5)]["headers"]
    payloads = [resolve(records, identifier(n)) for n in (2,4,6,8)]
    assert payloads == [COMPRESSED, COMPRESSED, COMPRESSED, CHANGED]
    unique_hashes = {sha256(x).hexdigest() for x in payloads}
    assert len(unique_hashes) == 2
    for rid, row in records.items():
        start = row["offset"]
        portion = dedup[start:start+row["length"]]
        recovered = read(portion)
        assert list(recovered) == [rid]
        assert recovered[rid]["raw"] == row["raw"]
    first = records[identifier(2)]
    rec = next(iter(ArchiveIterator(BytesIO(dedup[first["offset"]:first["offset"]+first["length"]]))))
    assert rec.content_stream().read() == HTML
    # Corrupt the content within a valid gzip envelope and retain original WARC
    # digest metadata. This checks the archive digester, not only gzip CRC.
    raw_record = gzip.decompress(dedup[first["offset"]:first["offset"]+first["length"]])
    idx = raw_record.index(COMPRESSED)
    changed_record = bytearray(raw_record)
    changed_record[idx+12] ^= 1
    try:
        read(gzip.compress(changed_record, mtime=0))
    except ArchiveLoadFailed:
        pass
    else:
        raise AssertionError("Digest verification did not reject mutation")
    print(json.dumps({
        "observations": 4,
        "statuses": [records[identifier(n)]["status"] for n in (2,4,6,8)],
        "unique_representation_payloads": len(unique_hashes),
        "archive_records": len(records),
        "indexed_random_access_roundtrips": len(records),
        "encoded_payload_exact": True,
        "decoded_html_exact": True,
        "duplicate_headers_preserved": True,
        "conditional_request_header_preserved": True,
        "revisit_reference_roundtrip": True,
        "body_mutation_rejected": True,
        "bytes_full_response_archive": len(complete),
        "bytes_revisit_archive": len(dedup),
        "note": "Synthetic tiny gzip-encoded payload; sizes are descriptive, not a storage benchmark."
    }, indent=2))

if __name__ == "__main__":
    main()
