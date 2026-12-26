"""Route M6a evidence to the existing board registry; no network or activation."""
from jobwatch.discovery.board_addresses import BoardAddress, from_registration

ROUTING_POLICY = "exact-provider-address-v1"
MAX_WORKDAY_LEADS = 50


def route_registration(conn, registration_id):
    """Conservative, idempotent staging into discovered_boards.

    The existing board namespace cannot distinguish equal slugs in different
    regions. Do not overwrite a known region from a later directory hint.
    A registered Workday source fixes the career-site spelling, because datasets
    often lower-case it. Two unregistered spellings remain a conflict.
    """
    from psycopg.types.json import Jsonb
    with conn.transaction():
        c = conn.execute("SELECT * FROM jobwatch.employer_registrations WHERE registration_id=%s",
                         (registration_id,)).fetchone()
        if not c:
            raise ValueError("unknown registration")
        if c["source_kind"]=="focused_crawl":
            # Unlike bulk static inventory, crawler candidates do not enter
            # the live board-check queue until explicitly reviewed.
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                         ("gjw:m6:employer-registration:"+registration_id,))
            review=conn.execute("""SELECT status FROM jobwatch.employer_registration_reviews
                WHERE registration=%s ORDER BY review_id DESC LIMIT 1""",(registration_id,)).fetchone()
            if not review or review["status"]!="accepted":
                return {"status":"review_required"}
        address = from_registration(c)
        if address is None:
            return {"status": "unresolved_address"}
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                     ("gjw:m6b:board:"+address.key,))
        prev = conn.execute("SELECT board_key FROM jobwatch.employer_registration_board_links WHERE registration=%s",
                            (registration_id,)).fetchone()
        if prev:
            return {"status": "reused", "board_key": prev["board_key"]}
        # Source region/case is authoritative for an established namespace.
        source = conn.execute("SELECT id,board,region FROM jobwatch.sources WHERE provider=%s AND lower(board)=%s",
                              (address.provider,address.board.lower())).fetchone()
        if source and address.provider == "workday":
            address = BoardAddress(address.provider, source["board"], address.region)
        for table in ("sources", "discovered_boards"):
            prior = conn.execute(f"SELECT board,region FROM jobwatch.{table} WHERE provider=%s AND lower(board)=%s",
                                 (address.provider,address.board.lower())).fetchone()
            if prior and (prior["region"] != address.region or
                          (address.provider=="workday" and not source and prior["board"]!=address.board)):
                return {"status":"conflicting_scope","board_key":address.key}
        # This stable summary is not a substitute for the per-row immutable
        # association/evidence. No dataset claims become official_website.
        directory_source = "registration:"+c["source_kind"]
        conn.execute("""INSERT INTO jobwatch.discovered_boards
             (board_key,provider,board,region,company_hint,uk_hint,directory_sources,directory_provenance,
              first_discovered_at,last_directory_seen_at,source_id)
             VALUES (%s,%s,%s,%s,%s,%s,ARRAY[%s],%s,clock_timestamp(),clock_timestamp(),%s)
             ON CONFLICT(board_key) DO NOTHING""",
             (address.key,address.provider,address.board,address.region,c["name"],c["uk_posting"],
              directory_source,Jsonb({directory_source:{"kind":"registration","policy":ROUTING_POLICY}}),
              source["id"] if source else None))
        # Recheck after insert/possible race with old directory ingestion.
        board=conn.execute("SELECT board,region FROM jobwatch.discovered_boards WHERE board_key=%s FOR UPDATE",
                           (address.key,)).fetchone()
        if board["region"] != address.region or (address.provider=="workday" and not source and board["board"]!=address.board):
            return {"status":"conflicting_scope","board_key":address.key}
        conn.execute("""UPDATE jobwatch.discovered_boards SET
          uk_hint=uk_hint OR %s, last_directory_seen_at=greatest(last_directory_seen_at,clock_timestamp()),
          directory_sources=CASE WHEN %s=ANY(directory_sources) THEN directory_sources ELSE array_append(directory_sources,%s) END,
          directory_provenance=directory_provenance || %s
          WHERE board_key=%s""", (c["uk_posting"],directory_source,directory_source,Jsonb({directory_source:{"kind":"registration","policy":ROUTING_POLICY}}),address.key))
        conn.execute("""INSERT INTO jobwatch.employer_registration_board_links(registration,board_key,routing_policy)
             VALUES (%s,%s,%s)""",(registration_id,address.key,ROUTING_POLICY))
        return {"status":"routed","board_key":address.key}


def route_batch(conn, registration_ids):
    """Bound the number of processed registrations, not the total employer population."""
    from itertools import islice
    items=list(islice(registration_ids,501))
    if len(items)>500:
        raise ValueError("registration routing limit is 500")
    from collections import Counter
    return dict(Counter(route_registration(conn,rid)["status"] for rid in items))


def workday_leads(conn, board, *, limit=MAX_WORKDAY_LEADS):
    """Freeze up to 50 distinct exact-board posting leads for a collection run.

    Latest positive UK observations first, early-career signals first. A dataset
    is never reinterpreted as a first-party observation.
    """
    from jobwatch.workday import job_link, parse_board
    if type(limit) is not int or not 1<=limit<=MAX_WORKDAY_LEADS:
        raise ValueError("invalid Workday lead limit")
    site=parse_board(board)
    key="workday:"+board.lower()
    rows=conn.execute("""SELECT registration_id,posting_url,early_career_title,observed_at
       FROM jobwatch.employer_registrations r JOIN jobwatch.employer_registration_board_links l
         ON l.registration=r.registration_id
       WHERE board_key=%s AND uk_posting AND posting_url IS NOT NULL
       ORDER BY early_career_title DESC,observed_at DESC,registration_id
       LIMIT %s""",(key,limit*10)).fetchall()
    result=[]
    seen=set()
    for row in rows:
        try:
            url,pid=job_link(row["posting_url"],site)
        except ValueError:
            continue
        if pid in seen:
            continue
        seen.add(pid)
        result.append({"registration_id":row["registration_id"],"url":url})
        if len(result)>=limit:
            break
    return result


def employer_website(url):
    """The website an employer record gives, or None. A board address is not a website and cannot vouch for itself."""
    from jobwatch.discovery.board_addresses import from_any_url
    from jobwatch.discovery.employer_seeds import public_url
    url = public_url(url or "")
    return None if not url or from_any_url(url) else url


def resolve_board_employer(conn, board, slug):
    """Resolve only an established employer supported by independent identity evidence.

    Return (employer_id, deferral_reason). Registration reviews come first, then the verified website. A new,
    independently verified board may create an employer only when no record shares its website, name or slug.
    """
    from jobwatch.discovery.board_addresses import from_any_url
    from jobwatch.discovery.employer_seeds import name_key, same_website
    from jobwatch.discovery.directory_discovery import _is_candidate_official_website
    official = board["official_website"]
    careers = board["careers_url"]
    if (board["identity_status"] != "verified_official_link" or not board["identity_evidence"]
            or not board["identity_checked_at"] or not _is_candidate_official_website(official)
            or not _is_candidate_official_website(careers) or not same_website(official, careers)):
        return None, "independent_identity_required"
    if conn.execute("SELECT to_regclass('jobwatch.employer_registration_board_links') AS rel").fetchone()["rel"]:
        reviews = conn.execute("""SELECT r.website_hint,x.status,x.employer,e.careers_url 
          FROM jobwatch.employer_registration_board_links l
          JOIN jobwatch.employer_registrations r ON r.registration_id=l.registration
          LEFT JOIN LATERAL (SELECT status,employer FROM jobwatch.employer_registration_reviews
           WHERE registration=r.registration_id ORDER BY review_id DESC LIMIT 1) x ON true
          LEFT JOIN jobwatch.employers e ON e.id=x.employer
          WHERE l.board_key=%s""", (board["board_key"],)).fetchall()
    else:
        reviews = []
    accepted = {r["employer"] for r in reviews if r["status"] == "accepted"}
    if len(accepted) > 1 or any(r["status"] == "disputed" for r in reviews):
        return None, "conflicting_registration_reviews"
    if accepted:
        matching = [r for r in reviews if r["status"] == "accepted"]
        # A reviewed association is not a first-party website assertion.
        # If a canonical URL exists, it must agree; otherwise require a
        # reviewed registration website hint that agrees with independent proof.
        if not all(same_website(employer_website(r["careers_url"]) or r["website_hint"], official) for r in matching):
            return None, "reviewed_employer_website_unresolved"
        return next(iter(accepted)), None
    if any(r["status"] == "rejected" for r in reviews):
        return None, "registration_review_rejected"
    company = name_key(board["company_hint"] or board["board"])
    employers = conn.execute("SELECT id,slug,name,careers_url FROM jobwatch.employers").fetchall()
    # Whose board it is once proven: the employer that records this very board, else the one that records this website.
    owners = [e for e in employers if (a := from_any_url(e["careers_url"] or "")) and (a.key, a.region) == (board["board_key"], board["region"])]
    owners = owners or [e for e in employers if same_website(employer_website(e["careers_url"]), official)]
    if len(owners) > 1:  # a group and its subsidiary, say: only an exact name decides
        owners = [e for e in owners if name_key(e["name"]) == company]
        if len(owners) != 1:
            return None, "employer_domain_ambiguous"
    ids = {e["id"] for e in owners}
    if any(e["id"] not in ids and (e["slug"] == slug or name_key(e["name"]) == company) for e in employers):
        return None, "employer_collision_without_domain_proof"
    if owners:
        return owners[0]["id"], None
    if reviews:
        return None, "registration_identity_review_required"
    return None, None


# Sources whose employer rests on a discovered board's identity, not on the owner's own mapping evidence.
BOARD_BASED = ("auto_activation:", "registration:")


def activation_blocks(conn, source_id, *, lock=True, proof=True):
    """The recorded reason against monitoring this source now, as a list; the one check for each path that sets 'monitored'.

    Call it inside the activating transaction, after locking the source row. It waits for a review of the same board
    that is being written, and later reviews wait for the activation. `lock=False` is for reports.

    `proof=False` looks only for contradictions: a dispute, a rejection or a changed scope. That is the question for a
    source that was already monitored, because missing proof is not evidence against it and a pause must stay reversible.
    """
    source = conn.execute("SELECT * FROM jobwatch.sources WHERE id=%s", (source_id,)).fetchone()
    if not source:
        raise ValueError("unknown source")
    key = f"{source['provider']}:{source['board'].lower()}"
    linked = bool(conn.execute("SELECT to_regclass('jobwatch.employer_registration_board_links') AS rel").fetchone()["rel"])
    links = lambda: [r["registration"] for r in conn.execute(
        "SELECT registration FROM jobwatch.employer_registration_board_links WHERE board_key=%s ORDER BY registration", (key,))]
    if linked and lock:
        # Same names and order as review_registration and route_registration: registrations, then the board.
        before = links()
        for rid in before:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("gjw:m6:employer-registration:"+rid,))
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("gjw:m6b:board:"+key,))
        if links() != before:
            return ["registration_links_changed"]  # a dataset row arrived meanwhile; the next run sees it
    board = conn.execute("SELECT * FROM jobwatch.discovered_boards WHERE board_key=%s" + (" FOR SHARE" if lock else ""), (key,)).fetchone()
    reviews = conn.execute("""SELECT x.status,x.employer FROM jobwatch.employer_registration_board_links l
        JOIN LATERAL (SELECT status,employer FROM jobwatch.employer_registration_reviews
          WHERE registration=l.registration ORDER BY review_id DESC LIMIT 1) x ON true
        WHERE l.board_key=%s""", (key,)).fetchall() if linked else []
    accepted = [r for r in reviews if r["status"] == "accepted"]
    if any(r["status"] == "disputed" for r in reviews) or any(r["employer"] != source["employer_id"] for r in accepted):
        return ["conflicting_registration_reviews"]
    if not (source["discovered_by"] or "").startswith(BOARD_BASED):
        return []
    if reviews and not accepted:
        return ["registration_review_rejected"]
    if board and (board["board"], board["region"]) != (source["board"], source["region"]):
        return ["source_scope_changed"]
    if board:
        from .identity_history import effective_board
        board, history = effective_board(conn, board)
        if not proof:
            history = [r for r in history if r == "identity_owner_rejected"]
        if history:
            return history
    if not proof:
        return []
    if not board:
        return ["board_record_missing"]
    if board["identity_status"] != "verified_official_link":
        return ["identity_not_verified_official"]
    from .auto_activation import _slugify
    employer, reason = resolve_board_employer(conn, board, _slugify(board["company_hint"], board["board"]))
    if reason or employer != source["employer_id"]:
        return [reason or "employer_association_changed"]
    return []


def identity_attention(conn):
    """Monitored sources that recorded evidence now contradicts, such as after a late dispute. For the owner; never pauses anything."""
    found = []
    for r in conn.execute("SELECT id,provider,board FROM jobwatch.sources WHERE status='monitored' ORDER BY id").fetchall():
        if reasons := activation_blocks(conn, r["id"], lock=False, proof=False):
            found.append({"source_id": r["id"], "board_key": f"{r['provider']}:{r['board'].lower()}", "reasons": reasons})
    return found


def stage_verified_board(conn, board_key, *, employer_id, actor):
    """Explicit owner staging of a verified registration board; never activation.

    Positive-only providers will continue to use the existing owner endpoint
    validation and activation workflow. The expected employer is an optimistic
    guard, not a way to override missing or conflicting evidence.
    """
    from jobwatch.postgres.auto_activation import _slugify
    if type(employer_id) is not int or employer_id < 1 or not isinstance(actor, str) or not actor.strip():
        raise ValueError("explicit expected employer and actor required")
    with conn.transaction():
        conn.execute("SELECT set_config('jobwatch.actor',%s,true)", (actor,))
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("gjw:m6b:board:"+board_key,))
        board = conn.execute("SELECT * FROM jobwatch.discovered_boards WHERE board_key=%s FOR UPDATE",
                             (board_key,)).fetchone()
        if not board:
            raise ValueError("unknown discovered board")
        from .identity_history import effective_board
        board, history = effective_board(conn, board)
        resolved, reason = resolve_board_employer(conn, board, _slugify(board["company_hint"],board["board"]))
        if history or reason or resolved != employer_id:
            raise ValueError((history or [reason])[0] or "expected employer association does not match")
        if board["source_id"] is not None:
            src = conn.execute("SELECT * FROM jobwatch.sources WHERE id=%s",(board["source_id"],)).fetchone()
            if (src["employer_id"],src["provider"],src["board"],src["region"]) != (
                    employer_id,board["provider"],board["board"],board["region"]):
                raise ValueError("existing source association conflicts")
            return src["id"]
        src = conn.execute("""SELECT * FROM jobwatch.sources WHERE provider=%s AND lower(board)=lower(%s)""",
                           (board["provider"],board["board"])).fetchone()
        if src:
            if (src["employer_id"],src["board"],src["region"]) != (employer_id,board["board"],board["region"]):
                raise ValueError("existing source association conflicts")
            sid = src["id"]
        else:
            sid=conn.execute("""INSERT INTO jobwatch.sources(provider,board,region,employer_id,status,
                validation_url,mapping_verified_at,mapping_verified_by,mapping_evidence,discovered_by)
                VALUES (%s,%s,%s,%s,'candidate',%s,%s,%s,%s,'registration:owner-reviewed') RETURNING id""",
                (board["provider"],board["board"],board["region"],employer_id,board["careers_url"],
                 board["identity_checked_at"],actor,board["identity_evidence"])).fetchone()["id"]
        conn.execute("UPDATE jobwatch.discovered_boards SET source_id=%s WHERE board_key=%s",(sid,board_key))
        return sid


def verify_routed_board(conn, board_key, *, get_bytes):
    """Explicit bounded verification through the existing static identity checker.

    A caller supplies the approved HTTP transport (or a fixture). No dataset
    website hint is fetched directly. Persist only the check receipt, not a
    fabricated capture or endpoint probe.
    """
    from jobwatch.discovery.directory_discovery import verify_board_identity
    board = conn.execute("SELECT * FROM jobwatch.discovered_boards WHERE board_key=%s",
                         (board_key,)).fetchone()
    if not board:
        raise ValueError("unknown discovered board")
    scope = tuple(board[k] for k in ("provider","board","region"))
    result = verify_board_identity(scope[0],scope[1],region=scope[2],get_bytes=get_bytes,
                                   company_hint=board["company_hint"],known_websites=known_websites(conn))
    save_identity(conn, board_key, scope, result)
    return result


def known_websites(conn):
    """Websites on record for employers. A board that names one of these needs no matching name."""
    return tuple(w for r in conn.execute("SELECT careers_url FROM jobwatch.employers WHERE careers_url IS NOT NULL ORDER BY id")
                 if (w := employer_website(r["careers_url"])))


class StaleIdentityCheck(ValueError):
    """The board was changed or checked again while this check was running; its result is dropped."""


def save_identity(conn, board_key, scope, result, *, method="ats_declared", run=None):
    """Record one identity result on a routed board, unless its scope changed or a newer check exists.

    Proof is replaced only by newer proof. A later check that merely fails to repeat it leaves the board as it
    was and returns False: a site that is down, redesigned or rendered by scripts does not disprove a link.
    Every check is also appended to the identity history, where that is installed.
    """
    from datetime import datetime
    from .identity_history import record_attempt
    with conn.transaction():
        current = conn.execute("SELECT * FROM jobwatch.discovered_boards WHERE board_key=%s FOR UPDATE",
                               (board_key,)).fetchone()
        if not current or (current["provider"],current["board"].lower(),current["region"]) != (scope[0],scope[1].lower(),scope[2]):
            raise StaleIdentityCheck("board scope changed during verification")
        # Do not replace a newer concurrent check with an older receipt.
        at = datetime.fromisoformat(result.checked_at.replace("Z","+00:00"))
        if current["identity_checked_at"] and current["identity_checked_at"] > at:
            raise StaleIdentityCheck("newer identity check already recorded")
        record_attempt(conn, current, result, at, method=method, run=run)
        if current["identity_status"] == "verified_official_link" and result.status != "verified_official_link":
            return False
        conn.execute("""UPDATE jobwatch.discovered_boards SET identity_status=%s,identity_checked_at=%s,
           identity_evidence=%s,official_website=coalesce(nullif(%s,''),official_website),careers_url=%s WHERE board_key=%s""",
           (result.status,at,result.evidence,result.official_website,result.careers_url,board_key))
        return True
