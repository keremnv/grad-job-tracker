"""Evidence-preserving registration and reviewed identity linkage, opt-in only.

The collector registers public candidates and publishes supported identifier
claims. An explicitly authorised owner/operator performs identity reviews.
No method here fetches URLs, merges canonical employers, or activates sources.
"""
from __future__ import annotations

from hashlib import sha256

from jobwatch.discovery.employer_seeds import (
    REVISION,
    Candidate,
    digest,
    host,
    name_key,
)

TRANSFORMATION = digest(["employer-registration", REVISION])
IDENTIFIER_TRANSFORMATION = digest(["employer-identifier", REVISION])


def _actor(conn, actor):
    if not isinstance(actor, str) or not actor.strip() or len(actor) > 256 or "\0" in actor:
        raise ValueError("explicit actor required")
    conn.execute("SELECT set_config('jobwatch.actor', %s, true)", (actor,))


def _lock(conn, registration_id):
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                 ("gjw:m6:employer-registration:" + registration_id,))


def _transformation(conn, key, definition):
    conn.execute("""INSERT INTO jobwatch.transformations(transformation_id,definition_key,revision)
        VALUES (%s,%s,%s) ON CONFLICT(transformation_id) DO NOTHING""", (key, definition, REVISION))


def _locator(conn, doc, candidate, field):
    if field is None:
        return None
    # Field names come from allowlisted adapters; the raw quote is the exact
    # JSON value in this local projection, not a claimed raw HTML/CSV offset.
    pointer = "/" + field.replace("~", "~0").replace("/", "~1")
    lid = digest(["registration-locator", doc, pointer])
    conn.execute("""INSERT INTO jobwatch.evidence_locators
        (evidence_locator_id,document,field_path,exact_quote,path_scheme)
        VALUES (%s,%s,%s,%s,'json_pointer') ON CONFLICT(evidence_locator_id) DO NOTHING""",
        (lid, doc, pointer, candidate.source_record[field]))
    return lid


def register_candidate(conn, candidate: Candidate, *, actor):
    """Atomic, idempotent registration. Return (registration_id, inserted)."""
    if not isinstance(candidate, Candidate):
        raise TypeError("Candidate required")
    rid = candidate.registration_id
    payload = candidate.payload
    body_digest = sha256(payload).hexdigest()
    resource = digest(["registration-source", candidate.source_uri])
    doc = digest(["registration-projection", rid])
    execution = digest(["registration-execution", rid])
    with conn.transaction():
        _actor(conn, actor)
        _lock(conn, rid)
        prev = conn.execute("SELECT registration_id FROM jobwatch.employer_registrations WHERE registration_id=%s",
                            (rid,)).fetchone()
        if prev:
            return rid, False
        conn.execute("""INSERT INTO jobwatch.resources(resource_id,uri,resource_kind)
            VALUES (%s,%s,'registration_source') ON CONFLICT(resource_id) DO NOTHING""",
            (resource, candidate.source_uri))
        conn.execute("""INSERT INTO jobwatch.payloads(sha256,byte_length,stored_bytes)
            VALUES (%s,%s,%s) ON CONFLICT(sha256) DO NOTHING""", (body_digest, len(payload), payload))
        stored = conn.execute("SELECT stored_bytes FROM jobwatch.payloads WHERE sha256=%s", (body_digest,)).fetchone()
        if bytes(stored["stored_bytes"]) != payload:
            raise ValueError("payload digest collision")
        _transformation(conn, TRANSFORMATION, "employer_registration_projection")
        conn.execute("""INSERT INTO jobwatch.transformation_executions(execution_id,operation,executed_at)
            VALUES (%s,%s,clock_timestamp())""", (execution, TRANSFORMATION))
        conn.execute("""INSERT INTO jobwatch.document_versions
            (document_version_id,content_digest,representation,payload,produced_by)
            VALUES (%s,%s,'employer_registration_projection',%s,%s)""",
            (doc, body_digest, body_digest, execution))
        name_loc = _locator(conn, doc, candidate, candidate.name_field)
        website_loc = _locator(conn, doc, candidate, candidate.website_field) if candidate.website_hint else None
        ident_loc = _locator(conn, doc, candidate, candidate.identifier_field) if candidate.identifier_value else None
        conn.execute("""INSERT INTO jobwatch.employer_registrations
            (registration_id,source_kind,resource,snapshot_sha256,row_locator,projection,produced_by,
             name_locator,name,name_key,website_hint,website_locator,identifier_namespace,identifier_value,
             identifier_locator,posting_url,board_url,provider_hint,board_hint,uk_posting,early_career_title,
             observed_at,submitted_by)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (rid, candidate.kind, resource, candidate.snapshot_sha256, candidate.row_locator, doc, execution,
             name_loc, candidate.name, name_key(candidate.name), candidate.website_hint, website_loc,
             candidate.identifier_namespace, candidate.identifier_value, ident_loc, candidate.posting_url,
             candidate.board_url, candidate.provider_hint, candidate.board_hint, candidate.uk_posting,
             candidate.early_career_title, candidate.observed_at, actor))
    return rid, True


def candidate_matches(conn, registration_id):
    """Classical blocker with inspectable reasons; no automatic acceptance."""
    c = conn.execute("SELECT * FROM jobwatch.employer_registrations WHERE registration_id=%s",
                     (registration_id,)).fetchone()
    if not c:
        raise ValueError("unknown registration")
    # The candidate's exact board hint is not sufficient to establish identity;
    # only use matching existing sources as an additional candidate signal.
    source_ids = set()
    if c["provider_hint"] and c["board_hint"]:
        source_ids = {r["employer_id"] for r in conn.execute(
            """SELECT employer_id FROM jobwatch.sources WHERE provider=%s AND lower(board)=lower(%s)
               AND employer_id IS NOT NULL""", (c["provider_hint"].lower(), c["board_hint"]))}
    if conn.execute("SELECT to_regclass('jobwatch.employer_registration_board_links') AS rel").fetchone()["rel"]:
        source_ids.update(r["employer_id"] for r in conn.execute("""
             SELECT s.employer_id FROM jobwatch.employer_registration_board_links l
             JOIN jobwatch.discovered_boards b ON b.board_key=l.board_key
             JOIN jobwatch.sources s ON s.provider=b.provider AND lower(s.board)=lower(b.board) AND s.region=b.region
             WHERE l.registration=%s AND s.employer_id IS NOT NULL""", (registration_id,)))
    identifier_ids = set()
    if c["identifier_value"]:
        identifier_ids = {r["employer"] for r in conn.execute(
            """SELECT r.employer FROM jobwatch.employer_identifier_claims i
               JOIN jobwatch.employer_registration_reviews r ON r.review_id=i.registration_review
               WHERE i.namespace=%s AND i.value=%s AND r.review_id=(
                 SELECT max(x.review_id) FROM jobwatch.employer_registration_reviews x WHERE x.registration=r.registration
               )""", (c["identifier_namespace"], c["identifier_value"]))}
    matches = []
    for e in conn.execute("SELECT id,name,careers_url FROM jobwatch.employers ORDER BY id"):
        reasons = []
        if name_key(e["name"]) == c["name_key"]:
            reasons.append("exact_normalised_name")
        if host(c["website_hint"]) and host(c["website_hint"]) == host(e["careers_url"]):
            reasons.append("same_host_hint")
        if e["id"] in source_ids:
            reasons.append("existing_board_association")
        if e["id"] in identifier_ids:
            reasons.append("same_reported_namespaced_identifier")
        if reasons:
            matches.append({"employer_id": e["id"], "reasons": reasons})
    return sorted(matches, key=lambda x: (-len(x["reasons"]), x["employer_id"]))


def latest_review(conn, registration_id):
    return conn.execute("""SELECT * FROM jobwatch.employer_registration_reviews
        WHERE registration=%s ORDER BY review_id DESC LIMIT 1""", (registration_id,)).fetchone()


def review_registration(conn, registration_id, *, employer_id=None, status, reason, actor,
                        expected_review_id):
    """Owner-only explicit review with optimistic guard. New employer creation
    remains an explicit owner registration, not an automatic effect of imports.
    Reconnect/read latest_review before retrying an uncertain write.
    """
    if status not in ("accepted", "rejected", "disputed") or (status == "accepted") != (employer_id is not None):
        raise ValueError("invalid review status or employer")
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 4096 or "\0" in reason:
        raise ValueError("review reason required")
    with conn.transaction():
        _actor(conn, actor)
        _lock(conn, registration_id)
        if not conn.execute("SELECT registration_id FROM jobwatch.employer_registrations WHERE registration_id=%s",
                            (registration_id,)).fetchone():
            raise ValueError("unknown registration")
        prev = latest_review(conn, registration_id)
        if (prev["review_id"] if prev else None) != expected_review_id:
            raise ValueError("registration review changed")
        row = conn.execute("""INSERT INTO jobwatch.employer_registration_reviews
            (registration,employer,status,reason,reviewed_by) VALUES (%s,%s,%s,%s,%s) RETURNING review_id""",
            (registration_id, employer_id, status, reason, actor)).fetchone()
    return row["review_id"]


def publish_identifier_claim(conn, registration_id, *, actor):
    """Publish a *candidate* external ID on the latest reviewed employer.

    Historical claims remain inspectable even after a review is revised. Consumers
    must join the latest review before using a claim as a current association.
    """
    with conn.transaction():
        _actor(conn, actor)
        _lock(conn, registration_id)
        review = latest_review(conn, registration_id)
        if not review or review["status"] != "accepted":
            return None
        c = conn.execute("SELECT * FROM jobwatch.employer_registrations WHERE registration_id=%s",
                         (registration_id,)).fetchone()
        if not c["identifier_value"]:
            return None
        aid = digest(["employer-identifier-assertion", registration_id, review["review_id"], REVISION])
        if conn.execute("SELECT assertion_id FROM jobwatch.assertions WHERE assertion_id=%s", (aid,)).fetchone():
            return aid
        _transformation(conn, IDENTIFIER_TRANSFORMATION, "reviewed_employer_identifier")
        conn.execute("""INSERT INTO jobwatch.transformation_executions(execution_id,operation,executed_at)
            VALUES (%s,%s,clock_timestamp())""", (aid, IDENTIFIER_TRANSFORMATION))
        conn.execute("INSERT INTO jobwatch.execution_input_documents VALUES (%s,%s)", (aid, c["projection"]))
        # Same ordering lock as M3, avoiding a new conflicting sequence.
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('gjw:m3:assertion-order',0))")
        order = conn.execute("SELECT coalesce(max(record_order),0)+1 AS n FROM jobwatch.assertions").fetchone()["n"]
        conn.execute("""INSERT INTO jobwatch.assertions
            (assertion_id,about_employer,basis,produced_by,recorded_at,record_order,scope_text)
            VALUES (%s,%s,'system_interpretation',%s,clock_timestamp(),%s,%s)""",
            (aid, review["employer"], aid, order, "Source-reported ID; reviewed registration association only"))
        conn.execute("""INSERT INTO jobwatch.employer_identifier_claims
            (employer_identifier_claim_id,assertion,namespace,value,status,registration_review)
            VALUES (%s,%s,%s,%s,'candidate',%s)""",
            (aid, aid, c["identifier_namespace"], c["identifier_value"], review["review_id"]))
        conn.execute("INSERT INTO jobwatch.assertion_support VALUES (%s,%s)", (aid, c["identifier_locator"]))
        return aid


def create_reviewed_employer(conn, registration_id, *, slug, name, reason, actor,
                             expected_review_id):
    """Explicit operator creation, paired atomically with its registration review.

    The operator supplies a canonical slug/name after checking identity. Do not
    use an unverified source website as the canonical careers URL.
    """
    with conn.transaction():
        _actor(conn, actor)
        _lock(conn, registration_id)
        prev = latest_review(conn, registration_id)
        if (prev["review_id"] if prev else None) != expected_review_id or (prev and prev["status"] == "accepted"):
            raise ValueError("registration already linked or review changed")
        employer_id = conn.execute("""INSERT INTO jobwatch.employers(slug,name)
            VALUES (%s,%s) RETURNING id""", (slug, name)).fetchone()["id"]
        review = review_registration(conn, registration_id, employer_id=employer_id,
                                     status="accepted", reason=reason, actor=actor,
                                     expected_review_id=expected_review_id)
    return employer_id, review


def registrations_needing_review(conn, *, limit=100):
    """Bounded queue; observed titles indicate priority, not suitability."""
    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("review limit must be 1..500")
    return conn.execute("""SELECT r.registration_id,r.name,r.website_hint,r.provider_hint,
            r.board_hint,r.early_career_title,r.uk_posting,r.source_kind,r.observed_at
        FROM jobwatch.employer_registrations r
        LEFT JOIN LATERAL (
            SELECT status FROM jobwatch.employer_registration_reviews x
            WHERE x.registration=r.registration_id ORDER BY review_id DESC LIMIT 1
        ) review ON true
        WHERE review.status IS NULL OR review.status='disputed'
        ORDER BY r.early_career_title DESC,r.uk_posting DESC,r.recorded_at,r.registration_id
        LIMIT %s""", (limit,)).fetchall()


def import_batch(conn, candidates, *, actor):
    """Import at most 500 candidates. Per-item commits permit safe exact replay."""
    from itertools import islice
    batch = list(islice(candidates, 501))
    if len(batch) > 500 or not all(isinstance(c, Candidate) for c in batch):
        raise ValueError("registration batch must contain at most 500 candidates")
    inserted = sum(register_candidate(conn, item, actor=actor)[1] for item in batch)
    return {"processed": len(batch), "inserted": inserted, "reused": len(batch)-inserted}
