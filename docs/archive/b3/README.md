# B3 · Evidence capture and WARC interchange

21 December 2026 · Proposed implementation direction

## Recommendation

Keep PostgreSQL as the operational authority. Store bounded original HTTP representation bytes in a separate content-addressed payload table (SHA-256, length, bytea) and keep observation receipts and representation metadata independently. Retain the existing parsed provider records and publication rules. Introduce WARC 1.1 export via warcio as a portable exchange and archival representation of the same evidence. Do not maintain a second authoritative archive or introduce S3 writes for each capture in the first slice. Reconsider external payload storage once measured storage, backup/restore or query costs justify it; existing S3 backups are unaffected.

The existing collection code preserves complete parsed provider records. Those records do not preserve original response syntax, board-level metadata or pagination bodies. B3 adds source-level evidence without weakening that guarantee.

| Logical role | Responsibility |
| --- | --- |
| FetchAttempt | Each network dispatch and outcome, including failures, redirects and conditional receipts. Preserve request identity, relevant headers, timestamps, status, scope and completeness. |
| CapturedRepresentation | What the response represents: resource, variant, media type/charset, content encoding, capture kind and payload reference. A receipt with 304 points to the applicable earlier representation; it is never an empty successful page. |
| Payload | Immutable bounded bytes, exact SHA-256 and length. Reuse only byte-identical content and verify integrity. This role can map to a PostgreSQL bytea table. |
| DocumentVersion | The immutable source/derived document analysed by UIMA, tied to representation(s), decoding and processing version. Byte equality alone does not establish equal interpretation if relevant metadata differs. |
| EvidenceLocator | Address within a particular source or document version, as already agreed. |

These are logical roles, not a new table requirement for each. Match to C1 and existing schema during integration. A bytes hash identifies content, not an employer, listing, source or time of observation.

## Capture boundaries

- Preserve complete bounded HTTP response bodies after transport framing removal, before content-encoding or charset decoding when supported. Preserve relevant original response headers, request method and URL, variant and validator metadata. Record selected header redactions explicitly; do not include session secrets or authentication in exports. The capture is an application-level representation, not a packet capture.
- Enforce both encoded and decoded size limits. Record partial and failed captures distinctly. A transport failure, denied request, partial body or challenge is never a complete enumeration. Keep useful diagnostic evidence bounded and separate from successful recruitment content.
- Preserve JSON and XML before parsing, ordinary HTML before processing, and embedded structured data through its source plus typed locators. Reprocessing may create new CAS/derived document versions while keeping the original bytes and receipts unchanged.
- Associate a 304 with the exact earlier resource representation and request variant/validator that was revalidated. If that evidence is missing or incompatible, record the receipt and acquire a complete representation under the normal budget. A 304 is a server assertion about selected content, not a byte comparison.
- A browser-rendered DOM is a distinct captured/derived representation with renderer version, settings, acquisition time and available input capture references. Keep relevant API responses when collected. Do not assume that a DOM is the original HTTP response or that a complete interactive session can be replayed. No screenshots or full asset archives by default. Make rendering explicit per eligible resource; count its usage and incremental discovery yield.
- WARC export reconstructs request/response records from retained application-level evidence. Adjust HTTP framing metadata when necessary to match the stored body, document omissions and transformations, preserve content coding, and keep the original observed headers separately when supported. Retain profile-aware references for unchanged captures. Record failed attempts without responses in the acquisition ledger or export metadata.

## Probe

[Script](probe.py) · [Results](results.json). Executed twice with identical output using CPython 3.12.16 and writer/reader modules from [warcio 1.8.2 at 65a4f78](https://github.com/webrecorder/warcio/tree/65a4f78a981760af1a57f9a4ed441803937a5691). No paid inference, live HTTP, AWS or production database operations.

The synthetic sequence is two 200 responses with the same gzip-encoded page, a 304 conditional response, and a changed 200 response. The writer uses WARC 1.1 request/response pairs, identical-payload-digest and server-not-modified revisit profiles. The reader recovered all eight indexed records individually by compressed offset and length, recovered the encoded bytes and decoded HTML exactly, preserved repeated headers and If-None-Match, and rejected a deliberately corrupted payload with intact gzip framing. Four observations retained two unique payloads. The example archive used 3,019 bytes rather than 3,069 with the repeated full response.

The archive sizes are for very small synthetic responses and do not predict operational storage cost. This is an interoperability probe of warcio's writer/reader and an explicit reference resolver, not independent WARC conformance validation or a browser replay test. The reader does not resolve revisit links for us. The fixture resolver checks reference/profile and identical-payload digest, but a production exporter/importer needs complete variant/validator, reference, uniqueness, partial capture and provenance checks. A WARC file checksum and WARC record digests complement, rather than remove, the authoritative SHA-256 payload identity.

## Alternatives

| Option | Disposition |
| --- | --- |
| Existing parsed evidence in PostgreSQL | Retain; extend with source-level representation bytes. |
| Separate bytea payload table and PostgreSQL metadata | Preferred initial storage. Atomic references and existing operational/backup model. PostgreSQL TOAST supports compressing/out-of-line storage of variable-length values; measure real DB/WAL/backup growth. |
| Content-addressed S3 objects with PostgreSQL references | Supported future placement if growth warrants it. Would require publish-after-durable-upload, reconciliation and coordinated recovery; avoid in the first slice. |
| WARC file as canonical store with SQL index | Viable at larger archive scale; requires a durable archive/index commit and reference resolution path. Prefer portable WARC export initially. |
| WACZ, full web replay infrastructure | Defer until a concrete interactive replay requirement. |

References: [WARC 1.1 specification](https://iipc.github.io/warc-specifications/specifications/warc-format/warc-1.1/), [warcio](https://github.com/webrecorder/warcio), [PostgreSQL TOAST](https://www.postgresql.org/docs/current/storage-toast.html), [current collection contract](../../POSTGRESQL_COLLECTION.md).
