"""Board identity over time: attempts, retries, questions for the owner and their answers.

Needs the proposed tables in sql/postgresql/proposals/identity_history.sql. Without them every function keeps the
earlier behaviour: one check per board, no history. No network, no scheduler, no writes to sources or vacancies.
"""
from datetime import datetime, timedelta, timezone

IDENTITY_TABLES = ("identity_attempts", "identity_reviews", "identity_decisions", "identity_host_cooldowns")
REVERIFY = timedelta(days=90)
# outcome: (days until the next check, failures after which automatic checks stop)
RETRY = {"transient_error": ((1, 3, 7), 4), "not_corroborated": ((14, 30, 60), 3), "blocked": ((14, 30), 3)}
OUTCOMES = {"verified_official_link": "verified", "domain_mismatch": "ambiguous"}


def installed(conn):
    return bool(conn.execute("SELECT to_regclass('jobwatch.identity_attempts') AS rel").fetchone()["rel"])


def next_state(outcome, streak, now, *, was_verified, declared):
    """(failure streak, next check or None, ask the owner?) after one attempt. Pure.

    declared: the board names a website, so there is one-way evidence that the owner can judge.
    Proof is never withdrawn here. When it can no longer be repeated the owner is asked, and checks go on.
    """
    if outcome == "verified":
        return 0, now + REVERIFY, False
    if outcome == "ambiguous":
        return streak, now + REVERIFY if was_verified else None, True
    delays, limit = RETRY[outcome]
    streak += 1
    again = now + timedelta(days=delays[min(streak, len(delays)) - 1])
    if was_verified:
        return streak, again, streak == limit
    return (streak, again, False) if streak < limit else (streak, None, declared and outcome != "transient_error")


def record_attempt(conn, board, result, at, *, method="ats_declared", run=None):
    """Append one check and schedule the next. `board` is the locked row as it was before the check."""
    if not installed(conn):
        return None
    outcome = result.outcome or OUTCOMES.get(result.status, "not_corroborated")
    attempt = conn.execute("""INSERT INTO jobwatch.identity_attempts(board_key,region,method,acquisition_run,status,outcome,reason,
          official_website,careers_url,evidence,requests,bytes_read,checked_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING attempt_id""",
        (board["board_key"], board["region"], method, run, result.status, outcome, result.reason or result.status, result.official_website,
         result.careers_url, result.evidence, result.requests_made, result.bytes_read, at)).fetchone()["attempt_id"]
    streak, again, ask = next_state(outcome, board["identity_failure_streak"], at,
        was_verified=board["identity_status"] == "verified_official_link", declared=bool(result.official_website))
    conn.execute("UPDATE jobwatch.discovered_boards SET identity_failure_streak=%s,identity_next_attempt_at=%s WHERE board_key=%s",
                 (streak, again, board["board_key"]))
    if ask:
        conn.execute("INSERT INTO jobwatch.identity_reviews(board_key,attempt,reason) VALUES (%s,%s,%s)",
                     (board["board_key"], attempt, result.reason or result.status))
    return attempt


def due(conn, board, now):
    """Should this board's identity be checked now? Without history: only if it never was."""
    if not installed(conn):
        return board["identity_status"] == "not_checked"
    row = conn.execute("SELECT * FROM jobwatch.board_identity_state WHERE board_key=%s", (board["board_key"],)).fetchone()
    if row["decision"] == "reject":
        return False
    return row["last_attempt"] is None and row["identity_status"] != "verified_official_link" or (
        row["identity_next_attempt_at"] is not None and row["identity_next_attempt_at"] <= now)


def cooling_hosts(conn, now):
    return {r["host"] for r in conn.execute("SELECT host FROM jobwatch.identity_host_cooldowns WHERE until>%s", (now,))} if installed(conn) else set()


def cool_down(conn, host, seconds, now):
    """Remember a 429 for later runs. It is not an attempt: nothing was learnt about the board."""
    if host and installed(conn):
        conn.execute("""INSERT INTO jobwatch.identity_host_cooldowns(host,until) VALUES (%s,%s)
            ON CONFLICT(host) DO UPDATE SET until=greatest(identity_host_cooldowns.until,EXCLUDED.until),events=identity_host_cooldowns.events+1""",
            (host, now + timedelta(seconds=seconds or 3600)))


def effective_board(conn, board):
    """The board as every gate must read it, and the reasons the history adds.

    A rejection stands until the owner answers again. An open question blocks. A confirmation supplies the website the
    owner inspected, and then passes through the same employer, review, validation and cap checks as any other proof.
    """
    if not installed(conn):
        return board, []
    s = conn.execute("SELECT * FROM jobwatch.board_identity_state WHERE board_key=%s", (board["board_key"],)).fetchone()
    if s["review_open"]:
        return board, ["identity_review_open"]
    if s["decision"] == "reject":
        return board, ["identity_owner_rejected"]
    if s["decision"] == "confirm" and board["identity_status"] != "verified_official_link":
        return {**board, "identity_status": "verified_official_link", "identity_checked_at": s["decision_checked_at"],
                "official_website": s["decided_website"], "careers_url": s["decided_website"],
                "identity_evidence": f"Owner decision {s['identity_decision_id']}: {s['wording']}"}, []
    if board["identity_status"] == "verified_official_link" or s["last_attempt"] is None:
        return board, []
    return board, ["identity_retry_pending" if s["identity_next_attempt_at"] else "identity_exhausted"]


def _owner(conn, actor):
    if not isinstance(actor, str) or not actor.strip():
        raise ValueError("explicit actor required")
    conn.execute("SELECT set_config('jobwatch.actor',%s,true)", (actor,))


def _lock(conn, board_key):
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("gjw:m6b:board:" + board_key,))
    row = conn.execute("SELECT * FROM jobwatch.board_identity_state WHERE board_key=%s", (board_key,)).fetchone()
    if not row:
        raise ValueError("unknown discovered board")
    return row


def request_review(conn, board_key, *, reason="owner_request", actor):
    """The owner questions a board, verified or not. It cannot be newly activated until they answer."""
    with conn.transaction():
        _owner(conn, actor)
        _lock(conn, board_key)
        return conn.execute("INSERT INTO jobwatch.identity_reviews(board_key,reason) VALUES (%s,%s) RETURNING identity_review_id",
                            (board_key, reason)).fetchone()["identity_review_id"]


def decide_review(conn, review_id, *, decision, official_website, wording, checked_at, actor, expected_decision_id):
    """Owner-only answer to the latest question about a board. A second answer to the same question corrects the first."""
    from jobwatch.discovery.directory_discovery import _is_candidate_official_website
    if decision not in ("confirm", "reject") or not isinstance(checked_at, datetime) or checked_at.utcoffset() is None or checked_at > datetime.now(timezone.utc):
        raise ValueError("invalid identity decision")
    if not _is_candidate_official_website(official_website):
        raise ValueError("the employer's own website is required, not a board or social page")
    with conn.transaction():
        _owner(conn, actor)
        review = conn.execute("SELECT board_key FROM jobwatch.identity_reviews WHERE identity_review_id=%s", (review_id,)).fetchone()
        if not review:
            raise ValueError("unknown identity review")
        state = _lock(conn, review["board_key"])
        if state["identity_review_id"] != review_id or state["identity_decision_id"] != expected_decision_id:
            raise ValueError("identity review changed")
        return conn.execute("""INSERT INTO jobwatch.identity_decisions(identity_review,board_key,decision,official_website,wording,checked_at,decided_by)
            VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING identity_decision_id""",
            (review_id, review["board_key"], decision, official_website, wording, checked_at, actor)).fetchone()["identity_decision_id"]
