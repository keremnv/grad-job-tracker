"""M2 identity verification cycle (collector role): queue, retry scheduling, employer resolution, history.

One bounded run:

1. **Employer-first discovery.** Watchlist employers without a source have their owner-recorded careers
   page scanned for exact ATS board references. New boards enter the same ``discovered_boards`` registry
   (``directory_sources`` ``watchlist:<slug>``) and are flagged for targeted probing.
2. **Verification** of due boards: watchlist-anchored first, then by UK-relevant yield, then due retries,
   then 90-day re-verifications. The owner-anchored method is tried before the ATS-declared crawl.
3. **History and state.** Every attempt is appended to ``identity_attempts``. ``discovered_boards`` holds
   only the derived current state (tier, failure streak, next attempt, employer link). Ambiguous or
   escalated boards get an append-only ``identity_reviews`` request.

Shadow mode (``dry_run``) runs the same network logic inside a READ ONLY transaction and writes nothing.
Nothing here touches ``sources``, postings, screening or activation; a failed attempt is never vacancy
evidence and never pauses anything.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import re
import time
from urllib.parse import urlsplit

from jobwatch.discovery import identity as idv
from jobwatch.discovery.directory_discovery import DiscoveryRateLimitError, MAX_RETRY_AFTER_S

from .collection import iso, safe
from .connection import DatabaseConfig, connect

ACTOR = "scheduled:identity-verify"
REVERIFY_AFTER = timedelta(days=90)
SCAN_EVERY = timedelta(days=30)
DEFAULT_COOLDOWN_S = 3600.0
VERIFIED_STATUSES = ("verified_official_link", "verified_owner_anchor")
TIER_STATUS = {"bidirectional": "verified_official_link", "owner_anchor": "verified_owner_anchor"}
# outcome -> (delays in days, attempts before terminal state)
RETRY_POLICY = {
    "transient_error": ((1, 3, 7), 4),
    "not_corroborated": ((14, 30, 60), 3),
    "blocked": ((14, 30), 3),
}
OUTCOME_RANK = {"verified": 0, "ambiguous": 1, "not_corroborated": 2, "blocked": 3, "transient_error": 4,
                "rate_limited": 5}
_CODE = re.compile(r"[a-z0-9_]{1,64}")


def _code(value: str, default: str = "unspecified") -> str:
    return value if isinstance(value, str) and _CODE.fullmatch(value) else default


# ----------------------------------------------------------------------------- pure state machine

def choose_decisive(attempts: list[idv.Attempt]) -> idv.Attempt:
    """The attempt that determines current state: verified > ambiguous > ... ; owner-anchored evidence is
    preferred among verified attempts; otherwise the later attempt wins a tie."""
    def key(item):
        i, a = item
        return (OUTCOME_RANK.get(a.outcome, 9), 0 if a.tier == "owner_anchor" else 1, -i)
    return min(enumerate(attempts), key=key)[1]


def next_state(prev: dict, decisive: idv.Attempt, now: datetime, *, cooldown_until: datetime | None = None) -> dict:
    """Derived ``discovered_boards`` identity state after an attempt (pure; never touches vacancies).

    A previously verified board is never automatically downgraded: a later failing or conflicting
    attempt is retained in history, flagged in ``identity_reason`` and retried, and an ambiguous result
    opens an owner review.
    """
    was_verified = prev.get("identity_status") in VERIFIED_STATUSES
    streak = int(prev.get("identity_failure_streak") or 0)
    out = {"identity_verifier_version": decisive.verifier_version, "open_review": False}
    o = decisive.outcome
    if o == "verified":
        out.update(identity_status=TIER_STATUS[decisive.tier], identity_tier=decisive.tier, identity_failure_streak=0,
                   identity_next_attempt_at=now + REVERIFY_AFTER, identity_reason="")
        return out
    if o == "rate_limited":
        out.update(identity_next_attempt_at=cooldown_until or now + timedelta(seconds=DEFAULT_COOLDOWN_S),
                   identity_reason=_code(decisive.reason_code))
        return out
    if o == "ambiguous":
        out["open_review"] = True
        if was_verified:
            out.update(identity_reason="reverification_ambiguous", identity_next_attempt_at=now + REVERIFY_AFTER)
        else:
            out.update(identity_status="escalated", identity_tier=decisive.tier, identity_next_attempt_at=None,
                       identity_reason=_code(decisive.reason_code))
        return out
    delays, limit = RETRY_POLICY.get(o, RETRY_POLICY["not_corroborated"])
    streak += 1
    out["identity_failure_streak"] = streak
    if was_verified:
        out.update(identity_reason="reverification_" + ("transient" if o == "transient_error" else "not_corroborated"),
                   identity_next_attempt_at=now + timedelta(days=delays[min(streak, len(delays)) - 1]))
        return out
    if streak >= limit:
        if o != "transient_error" and decisive.tier == "ats_declared":
            out.update(identity_status="escalated", identity_tier="ats_declared", identity_next_attempt_at=None,
                       identity_reason=_code(decisive.reason_code), open_review=True)
        else:
            out.update(identity_status="exhausted", identity_tier=decisive.tier if decisive.tier != "none" else "none",
                       identity_next_attempt_at=None, identity_reason=_code(decisive.reason_code))
        return out
    status = prev.get("identity_status") or "not_checked"
    if o != "transient_error" or status in ("not_checked", "escalated", "exhausted"):
        status = "hosted_link_only" if decisive.tier == "ats_declared" else "unverified_js_or_blocked"
    out.update(identity_status=status, identity_tier=decisive.tier,
               identity_next_attempt_at=now + timedelta(days=delays[min(streak, len(delays)) - 1]),
               identity_reason=_code(decisive.reason_code))
    return out


# ----------------------------------------------------------------------------- employers

def _employer_domain(e: dict) -> str:
    url = e.get("careers_url") or ""
    if idv.board_ref_from_url(url):
        return ""  # an ATS URL says nothing about the employer's own domain
    return idv.url_domain(url) if url.startswith("https://") else ""


def slugify(name: str, fallback: str) -> str:
    raw = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    if not raw:
        raw = re.sub(r"[^a-z0-9]+", "-", fallback.lower()).strip("-")
    return raw or "employer"


def resolve_employer(board: dict, attempt: idv.Attempt, employers: list[dict], linked_domains: dict[str, set[int]]) -> tuple[int | None, dict | None]:
    """Link by verified identity, never by name alone. Returns (employer_id, conflict)."""
    if attempt.method == "owner_anchor" and attempt.employer_id:
        return attempt.employer_id, None
    # The owner recorded this exact board as an employer's careers URL. That record cannot authenticate
    # the board, but once independent bidirectional evidence has, it identifies which employer it is.
    target = (board["provider"], board["board"].lower())
    recorded = {e["id"] for e in employers
                if (lambda r: r is not None and (r[0], r[1]) == target)(idv.board_ref_from_url(e.get("careers_url") or ""))}
    if len(recorded) == 1:
        return next(iter(recorded)), None
    if len(recorded) > 1:
        return None, {"kind": "multiple_employers_record_board", "employer_ids": sorted(recorded)}
    domain = attempt.official_domain
    ids = {e["id"] for e in employers if domain and _employer_domain(e) == domain} | set(linked_domains.get(domain, set()))
    if len(ids) == 1:
        return next(iter(ids)), None
    if len(ids) > 1:
        return None, {"kind": "multiple_employers_for_domain", "domain": domain, "employer_ids": sorted(ids)}
    slug = slugify(board.get("company_hint") or board["board"], board["board"])
    clash = next((e for e in employers if e["slug"] == slug), None)
    if clash is not None:
        other = _employer_domain(clash)
        return None, {"kind": "employer_slug_domain_conflict" if other else "employer_slug_unverifiable",
                      "slug": slug, "employer_id": clash["id"], "employer_domain": other, "board_domain": domain}
    return None, None


def hint_employers(board: dict, employers: list[dict]) -> list[dict]:
    """Candidate anchors by slug/name similarity: a *hint* to try the employer's page, never identity."""
    b = board["board"].lower()
    hint = (board.get("company_hint") or "").lower()
    out = []
    for e in employers:
        slug = e["slug"]
        if b in (slug, slug.replace("-", ""), slug.split("-")[0]) or (hint and hint == (e.get("name") or "").lower()):
            out.append(e)
    return out


# ----------------------------------------------------------------------------- run

def _has_m2_schema(conn) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM information_schema.columns WHERE table_schema='jobwatch' AND table_name='discovered_boards' "
        "AND column_name='identity_tier'").fetchone())


@contextmanager
def _lock(conn, enabled: bool):
    if not enabled:
        yield True
        return
    got = conn.execute("SELECT pg_try_advisory_lock(hashtextextended('jobwatch.identity-verify', 0)) AS ok").fetchone()["ok"]
    try:
        yield got
    finally:
        if got:
            conn.execute("SELECT pg_advisory_unlock(hashtextextended('jobwatch.identity-verify', 0))")


def _load(conn, now: datetime, m2: bool) -> dict:
    employers = conn.execute(
        "SELECT e.id, e.slug, e.name, e.careers_url, e.watch_status, "
        "EXISTS (SELECT 1 FROM jobwatch.sources s WHERE s.employer_id = e.id) AS has_source "
        "FROM jobwatch.employers e ORDER BY e.id").fetchall()
    if m2:
        boards = conn.execute(
            "SELECT * FROM jobwatch.discovered_boards b WHERE "
            " (b.source_id IS NULL AND b.identity_status NOT IN ('verified_official_link','verified_owner_anchor') AND ("
            "   (b.identity_status = 'not_checked' AND b.identity_next_attempt_at IS NULL)"
            "   OR b.identity_verifier_version <> %s OR b.identity_next_attempt_at <= %s)"
            "  AND (b.probe_status = 'active_uk_relevant' OR EXISTS (SELECT 1 FROM unnest(b.directory_sources) d WHERE d LIKE 'watchlist:%%')))"
            " OR (b.identity_status IN ('verified_official_link','verified_owner_anchor') AND b.identity_next_attempt_at <= %s)",
            (idv.VERIFIER_VERSION, now, now)).fetchall()
        cooldowns = {r["host"]: r["cooldown_until"] for r in conn.execute(
            "SELECT host, cooldown_until FROM jobwatch.identity_host_cooldowns WHERE cooldown_until > %s", (now,))}
        scanned = {r["employer_id"]: r for r in conn.execute(
            "SELECT DISTINCT ON (employer_id) employer_id, finished_at, verifier_version FROM jobwatch.identity_attempts "
            "WHERE method = 'watchlist_scan' ORDER BY employer_id, id DESC")}
        linked = conn.execute(
            "SELECT identity_domain, employer_id FROM jobwatch.discovered_boards "
            "WHERE employer_id IS NOT NULL AND identity_domain <> ''").fetchall()
    else:  # shadow against a pre-0016 schema: every unverified UK-relevant/watchlist board is due
        boards = conn.execute(
            "SELECT * FROM jobwatch.discovered_boards b WHERE b.source_id IS NULL "
            "AND b.identity_status <> 'verified_official_link' AND b.probe_status = 'active_uk_relevant'").fetchall()
        cooldowns, scanned, linked = {}, {}, []
    all_keys = {r["board_key"]: r for r in conn.execute(
        "SELECT board_key, provider, board, region, company_hint, official_website, directory_sources, probe_status, "
        "identity_status, source_id FROM jobwatch.discovered_boards")}
    linked_domains: dict[str, set[int]] = {}
    for r in linked:
        linked_domains.setdefault(r["identity_domain"], set()).add(r["employer_id"])
    return {"employers": [dict(e) for e in employers], "boards": [dict(b) for b in boards], "cooldowns": cooldowns,
            "scanned": scanned, "linked_domains": linked_domains, "all_boards": all_keys}


def _evidence_text(a: idv.Attempt, slug: str | None) -> str:
    if a.outcome == "verified":
        anchor = f"owner-recorded careers page of {slug}" if a.method == "owner_anchor" else f"{a.anchor_kind} {a.anchor_url}"
        return safe(f"{a.method}: {a.evidence.get('page_url')} references {a.evidence.get('board_ref')} "
                    f"(anchor: {anchor}; checked {iso(a.finished_at)}; {a.verifier_version})")[:2000]
    return safe(f"{a.method}: {a.outcome}/{a.reason_code} (anchor {a.anchor_kind} {a.anchor_url}; checked "
                f"{iso(a.finished_at)}; {a.verifier_version})")[:2000]


def run_identity_cycle(
    conn,
    *,
    dry_run: bool = False,
    get_once=idv.default_get_once,
    pause=time.sleep,
    now: datetime | None = None,
    max_attempts: int = 40,
    max_requests: int = 200,
    max_bytes: int = 24 * 1024 * 1024,
    max_pages: int = idv.MAX_PAGES,
    max_depth: int = idv.MAX_DEPTH,
    max_scans: int = 30,
    host_pause_s: float = idv.HOST_PAUSE_S,
    board_keys: tuple[str, ...] | None = None,
    include_scans: bool = True,
) -> dict:
    t0 = time.monotonic()
    at = now or datetime.now(timezone.utc)
    summary: dict = {
        "operation": "identity-verify", "dry_run": dry_run, "verifier_version": idv.VERIFIER_VERSION,
        "budget": {"max_attempts": max_attempts, "max_requests": max_requests, "max_bytes": max_bytes,
                   "max_pages": max_pages, "max_depth": max_depth},
        "attempts": 0, "boards_verified": 0, "outcomes": {}, "reasons": {}, "tiers": {}, "methods": {},
        "scans": 0, "scan_outcomes": {}, "watchlist_boards_found": 0, "watchlist_boards_created": 0,
        "watchlist_boards_flagged": 0, "reviews_opened": 0, "employers_linked": 0, "cooldowns_set": 0,
        "rate_limit_events": 0, "budget_exhausted": None, "queue": {}, "queue_remaining": {}, "results": [],
        "locked_by_concurrent_run": False,
    }
    with _lock(conn, not dry_run) as got:
        if not got:
            summary["locked_by_concurrent_run"] = True
            return summary
        # Shadow mode: every statement runs in its own READ ONLY autocommit transaction, so the database
        # rejects any write and no transaction is ever held open across network I/O (idle-in-transaction
        # timeouts). Real runs likewise read in autocommit and write only in short transactions.
        if dry_run:
            conn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
        try:
            _run(conn, summary, at, dry_run=dry_run, get_once=get_once, pause=pause, max_attempts=max_attempts,
                 max_requests=max_requests, max_bytes=max_bytes, max_pages=max_pages, max_depth=max_depth,
                 max_scans=max_scans, host_pause_s=host_pause_s, board_keys=board_keys, include_scans=include_scans)
        finally:
            if dry_run and not conn.closed:
                conn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ WRITE")
    summary["elapsed_s"] = round(time.monotonic() - t0, 2)
    return summary


def _run(conn, summary, at, *, dry_run, get_once, pause, max_attempts, max_requests, max_bytes, max_pages, max_depth,
         max_scans, host_pause_s, board_keys, include_scans):
    m2 = _has_m2_schema(conn)
    summary["schema"] = "m2" if m2 else "pre_m2_shadow_only"
    if not m2 and not dry_run:
        raise RuntimeError("identity verification writes require migration 0016")
    state = _load(conn, at, m2)
    employers, all_boards = state["employers"], state["all_boards"]
    emp_by_id = {e["id"]: e for e in employers}
    budget = idv.Budget(max_requests=max_requests, max_bytes=max_bytes)
    cooldowns = dict(state["cooldowns"])
    session = idv.Session(get_once, budget=budget, cooldowns=cooldowns, pause=pause, now=lambda: datetime.now(timezone.utc),
                          host_pause_s=host_pause_s)
    reasons, outcomes, tiers, methods, scan_outcomes = Counter(), Counter(), Counter(), Counter(), Counter()

    def write(fn):
        if dry_run:
            return None
        with conn.transaction():
            conn.execute("SELECT set_config('jobwatch.actor', %s, true)", (ACTOR,))
            return fn()

    def insert_attempt(a: idv.Attempt) -> int | None:
        from psycopg.types.json import Jsonb
        row = a.row()
        if dry_run:
            return None
        return conn.execute(
            "INSERT INTO jobwatch.identity_attempts(board_key, employer_id, verifier_version, method, anchor_kind, anchor_url, "
            "redirect_chain, pages, outcome, tier, reason_code, official_domain, evidence, conflicts, requests, bytes, "
            "started_at, finished_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            (row["board_key"], row["employer_id"], row["verifier_version"], row["method"], row["anchor_kind"],
             safe(row["anchor_url"])[:2000], Jsonb(safe(row["redirect_chain"])), Jsonb(safe(row["pages"])),
             row["outcome"], row["tier"], _code(row["reason_code"]), row["official_domain"][:253],
             Jsonb(safe(row["evidence"])), Jsonb(safe(row["conflicts"])), row["requests"], row["bytes"],
             row["started_at"] or at, row["finished_at"] or at)).fetchone()["id"]

    def set_cooldown(c: dict | None):
        if not c or not c.get("host"):
            return None
        wait = min(float(c.get("retry_after_s") or DEFAULT_COOLDOWN_S), MAX_RETRY_AFTER_S)
        until = datetime.now(timezone.utc) + timedelta(seconds=wait)
        cooldowns[c["host"]] = until
        summary["cooldowns_set"] += 1
        if not dry_run and re.fullmatch(r"[a-z0-9.-]{1,253}", c["host"]):
            conn.execute(
                "INSERT INTO jobwatch.identity_host_cooldowns(host, cooldown_until, reason_code, retry_after_s) "
                "VALUES (%s,%s,'http_429',%s) ON CONFLICT (host) DO UPDATE SET cooldown_until=greatest("
                "jobwatch.identity_host_cooldowns.cooldown_until, EXCLUDED.cooldown_until), retry_after_s=EXCLUDED.retry_after_s, "
                "events=jobwatch.identity_host_cooldowns.events+1, last_set_at=clock_timestamp()",
                (c["host"], until, int(c["retry_after_s"]) if c.get("retry_after_s") is not None else None))
        return until

    # ---------------------------------------------------------------- 1. employer-first discovery
    anchors_found: dict[str, list[tuple[dict, dict]]] = {}   # board_key -> [(employer, ref)]
    new_boards: dict[str, dict] = {}
    scans_due = []
    if include_scans and not board_keys:
        for e in employers:
            if e["has_source"] or not (e.get("careers_url") or "").strip():
                continue
            last = state["scanned"].get(e["id"])
            if last and last["verifier_version"] == idv.VERIFIER_VERSION and last["finished_at"] > at - SCAN_EVERY:
                continue
            scans_due.append(e)
    summary["queue"]["scans_due"] = len(scans_due)
    scans_done = 0
    for e in scans_due:
        if scans_done >= max_scans or summary["attempts"] >= max_attempts:
            break
        try:
            a = idv.scan_employer(session, e, max_pages=max_pages, max_depth=max_depth)
        except idv.BudgetExhausted as exc:
            summary["budget_exhausted"] = str(exc)
            break
        scans_done += 1
        summary["scans"] += 1
        summary["attempts"] += 1
        scan_outcomes[a.outcome + ":" + a.reason_code] += 1
        until = set_cooldown(a.cooldown)
        refs = a.evidence.get("board_refs") or []
        summary["watchlist_boards_found"] += len(refs)
        created, flagged = [], []

        def apply_scan(a=a, e=e, refs=refs, created=created, flagged=flagged):
            from psycopg.types.json import Jsonb
            scan_id = insert_attempt(a)
            for ref in refs:
                key = f"{ref['provider']}:{ref['board']}"
                tag = f"watchlist:{e['slug']}"
                prov = {"employer_id": e["id"], "page_url": safe(ref["page_url"])[:2000], "scan_attempt_id": scan_id,
                        "self_referential": bool(ref.get("self_referential")), "checked_at": iso(a.finished_at)}
                row = conn.execute("SELECT board_key, directory_sources, probe_status FROM jobwatch.discovered_boards "
                                   "WHERE board_key=%s FOR UPDATE", (key,)).fetchone()
                if row is None:
                    conn.execute(
                        "INSERT INTO jobwatch.discovered_boards(board_key, provider, board, region, company_hint, "
                        "directory_sources, directory_provenance, first_discovered_at, last_directory_seen_at, "
                        "investigation_requested_at, investigation_requested_by, investigation_reason) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'identity:watchlist_scan',%s)",
                        (key, ref["provider"], ref["board"], ref["region"], safe(e.get("name") or "")[:200], [tag],
                         Jsonb({tag: prov}), at, at, at, "referenced by watchlist employer careers page"))
                    created.append(key)
                else:
                    conn.execute(
                        "UPDATE jobwatch.discovered_boards SET directory_sources = CASE WHEN %s = ANY(directory_sources) "
                        "THEN directory_sources ELSE directory_sources || %s END, "
                        "directory_provenance = directory_provenance || %s, last_directory_seen_at = greatest(last_directory_seen_at, %s), "
                        "investigation_requested_at = CASE WHEN probe_status = 'unprobed' AND source_id IS NULL "
                        "  THEN coalesce(investigation_requested_at, %s) ELSE investigation_requested_at END, "
                        "investigation_requested_by = CASE WHEN probe_status = 'unprobed' AND source_id IS NULL "
                        "  THEN coalesce(investigation_requested_by, 'identity:watchlist_scan') ELSE investigation_requested_by END "
                        "WHERE board_key = %s", (tag, [tag], Jsonb({tag: prov}), at, at, key))
                    if row["probe_status"] == "unprobed":
                        flagged.append(key)
            return scan_id

        scan_id = write(apply_scan)
        if dry_run:
            for ref in refs:
                key = f"{ref['provider']}:{ref['board']}"
                (flagged if key in all_boards else created).append(key)
        summary["watchlist_boards_created"] += len(created)
        summary["watchlist_boards_flagged"] += len(flagged)
        summary["results"].append({"kind": "watchlist_scan", "employer": e["slug"], "outcome": a.outcome,
                                   "reason": a.reason_code, "refs": [f"{r['provider']}:{r['board']}" + (" (self)" if r.get("self_referential") else "")
                                                                     for r in refs], "created": created,
                                   "requests": a.requests, "bytes": a.bytes, "pages": len(a.pages)})
        for ref in refs:
            key = f"{ref['provider']}:{ref['board']}"
            anchors_found.setdefault(key, []).append((e, {**ref, "scan_attempt_id": scan_id, "scan": a}))
            if key not in all_boards and key not in new_boards:
                new_boards[key] = {"board_key": key, "provider": ref["provider"], "board": ref["board"],
                                   "region": ref["region"], "company_hint": e.get("name") or "", "official_website": "",
                                   "directory_sources": [f"watchlist:{e['slug']}"], "probe_status": "unprobed",
                                   "identity_status": "not_checked", "identity_failure_streak": 0, "source_id": None,
                                   "priority_vacancies": 0, "review_vacancies": 0, "uk_vacancies": 0}
    summary["queue_remaining"]["scans"] = max(0, len(scans_due) - scans_done)

    # Targeted probing for name-matched watchlist boards that have never been probed. A name match is only
    # a reason to look (probe priority), never identity evidence.
    if include_scans and not board_keys:
        watch = [e for e in employers if not e["has_source"]]
        hinted = sorted(k for k, b in all_boards.items()
                        if b["probe_status"] == "unprobed" and b["source_id"] is None and hint_employers(b, watch))
        summary["watchlist_hint_boards"] = len(hinted)

        def flag_hints():
            if not hinted:
                return 0
            return conn.execute(
                "UPDATE jobwatch.discovered_boards SET investigation_requested_at=%s, "
                "investigation_requested_by='identity:watchlist_hint', "
                "investigation_reason='name matches a watchlist employer without a source; probe to check vacancies' "
                "WHERE board_key = ANY(%s) AND investigation_requested_at IS NULL AND source_id IS NULL "
                "AND probe_status='unprobed'", (at, hinted)).rowcount
        flagged_hints = write(flag_hints)
        summary["watchlist_hint_boards_flagged"] = flagged_hints if flagged_hints is not None else len(hinted)
        summary["watchlist_hint_board_keys"] = hinted[:25]

    # ---------------------------------------------------------------- 2. board queue
    due = {b["board_key"]: b for b in state["boards"]}
    for key, b in new_boards.items():
        due.setdefault(key, b)
    for key in anchors_found:  # boards referenced by an employer page this run are always evaluated
        if key not in due and key in all_boards and all_boards[key]["source_id"] is None \
                and all_boards[key]["identity_status"] not in VERIFIED_STATUSES:
            row = conn.execute("SELECT * FROM jobwatch.discovered_boards WHERE board_key=%s", (key,)).fetchone()
            if row:
                due[key] = dict(row)
    if board_keys:
        wanted = {k.lower() for k in board_keys}
        due = {k: v for k, v in due.items() if k in wanted}
        for k in wanted - set(due):
            row = conn.execute("SELECT * FROM jobwatch.discovered_boards WHERE board_key=%s", (k,)).fetchone()
            if row:
                due[k] = dict(row)

    def watch_anchored(b):
        return b["board_key"] in anchors_found or any(str(d).startswith("watchlist:") for d in (b.get("directory_sources") or ()))\
            or bool(hint_employers(b, employers))

    def order(b):
        reverify = b.get("identity_status") in VERIFIED_STATUSES
        return (1 if reverify else 0, 0 if watch_anchored(b) else 1,
                -(int(b.get("priority_vacancies") or 0) + int(b.get("review_vacancies") or 0)),
                -int(b.get("uk_vacancies") or 0), b["board_key"])

    queue = sorted(due.values(), key=order)
    summary["queue"].update({"boards_due": len(queue),
                             "watchlist_anchored": sum(1 for b in queue if watch_anchored(b)),
                             "reverification": sum(1 for b in queue if b.get("identity_status") in VERIFIED_STATUSES)})
    processed = 0
    for b in queue:
        if summary["attempts"] >= max_attempts:
            summary["budget_exhausted"] = summary["budget_exhausted"] or "max_attempts"
            break
        if b.get("provider") not in idv.SUPPORTED_BOARD_PROVIDERS:
            continue
        made: list[idv.Attempt] = []
        try:
            # (a) owner-anchored: employer pages already scanned this run (no extra requests) ...
            seen_emp: set[int] = set()
            for e, ref in anchors_found.get(b["board_key"], []):
                seen_emp.add(e["id"])
                scan: idv.Attempt = ref["scan"]
                a = idv.Attempt("owner_anchor", b["board_key"], anchor_kind="owner_recorded", anchor_url=e["careers_url"],
                                employer_id=e["id"], started_at=scan.started_at, finished_at=scan.finished_at,
                                redirect_chain=list(scan.redirect_chain), official_domain=scan.official_domain)
                if ref.get("self_referential"):
                    a.outcome, a.reason_code = "not_corroborated", "owner_url_is_board_needs_independent_provenance"
                else:
                    a.outcome, a.tier, a.reason_code = "verified", "owner_anchor", "board_referenced"
                    a.evidence = {"board_ref": b["board_key"], "page_url": ref["page_url"],
                                  "scan_attempt_id": ref.get("scan_attempt_id")}
                    a.careers_url = ref["page_url"]
                    a.website = f"https://{urlsplit(ref['page_url']).hostname}/"
                made.append(a)
            # ... then hinted or previously-tagged watchlist employers not yet tried.
            if not any(a.outcome == "verified" for a in made):
                tagged = [emp for emp in employers
                          if f"watchlist:{emp['slug']}" in (b.get("directory_sources") or ())]
                for e in (tagged + hint_employers(b, employers))[:3]:
                    if e["id"] in seen_emp or not (e.get("careers_url") or "").strip():
                        continue
                    seen_emp.add(e["id"])
                    made.append(idv.verify_owner_anchor(session, b, e, max_pages=max_pages, max_depth=max_depth))
            verified_emps = {a.employer_id for a in made if a.outcome == "verified" and a.method == "owner_anchor"}
            if len(verified_emps) > 1:
                for a in made:
                    if a.outcome == "verified":
                        a.outcome, a.tier, a.reason_code = "ambiguous", "none", "multiple_employers_reference_board"
                        a.conflicts.append({"kind": "multiple_employers_reference_board", "employer_ids": sorted(verified_emps)})
            # (b) ATS-declared website + bidirectional crawl, unless already owner-anchored.
            if not any(a.outcome == "verified" for a in made) and not any(a.outcome == "ambiguous" for a in made):
                made.append(idv.verify_ats_declared(session, b, max_pages=max_pages, max_depth=max_depth))
        except idv.BudgetExhausted as exc:
            summary["budget_exhausted"] = str(exc)
            break  # the in-flight attempt is abandoned and not recorded; the board stays due
        processed += 1
        decisive = choose_decisive(made)
        employer_id, conflict = (None, None)
        if decisive.outcome == "verified":
            employer_id, conflict = resolve_employer(b, decisive, employers, state["linked_domains"])
            if conflict:
                decisive.outcome, decisive.reason_code = "ambiguous", _code(conflict["kind"])
                decisive.tier = "ats_declared" if decisive.method == "ats_declared_crawl" else "none"
                decisive.conflicts.append(conflict)
        until = None
        for a in made:
            if a.cooldown:
                until = set_cooldown(a.cooldown) or until
        st = next_state(b, decisive, at, cooldown_until=until)
        summary["attempts"] += sum(1 for _ in made)
        for a in made:
            outcomes[a.outcome] += 1
            reasons[a.reason_code] += 1
            methods[a.method] += 1
        tiers[decisive.tier if decisive.outcome == "verified" else "none"] += 1
        if decisive.outcome == "verified":
            summary["boards_verified"] += 1
        if employer_id:
            summary["employers_linked"] += 1
        slug = emp_by_id.get(decisive.employer_id or employer_id or -1, {}).get("slug")

        def apply_board(b=b, made=made, decisive=decisive, st=st, employer_id=employer_id, slug=slug):
            ids = [insert_attempt(a) for a in made]
            decisive_id = ids[made.index(decisive)]
            exists = conn.execute("SELECT 1 FROM jobwatch.discovered_boards WHERE board_key=%s", (b["board_key"],)).fetchone()
            if not exists:
                return None
            sets = {k: v for k, v in st.items() if k != "open_review"}
            sets.update(identity_attempt_count=None, identity_last_attempt_id=decisive_id, identity_checked_at=decisive.finished_at,
                        identity_evidence=_evidence_text(decisive, slug))
            if decisive.outcome == "verified":
                sets.update(careers_url=safe(decisive.careers_url)[:2000], official_website=safe(decisive.website)[:2000],
                            identity_domain=decisive.official_domain[:253])
                if employer_id or decisive.employer_id:
                    sets["employer_id"] = employer_id or decisive.employer_id
            elif decisive.website and b.get("identity_status") not in VERIFIED_STATUSES:
                sets["official_website"] = safe(decisive.website)[:2000]
            cols = [k for k in sets if k != "identity_attempt_count"]
            conn.execute(
                "UPDATE jobwatch.discovered_boards SET " + ", ".join(f"{c}=%s" for c in cols)
                + ", identity_attempt_count = identity_attempt_count + %s WHERE board_key=%s",
                [sets[c] for c in cols] + [len(made), b["board_key"]])
            if st["open_review"]:
                conn.execute("INSERT INTO jobwatch.identity_reviews(board_key, attempt_id, reason_code) VALUES (%s,%s,%s)",
                             (b["board_key"], decisive_id, _code(decisive.reason_code)))
            return decisive_id

        write(apply_board)
        if st["open_review"]:
            summary["reviews_opened"] += 1
        summary["results"].append({
            "kind": "board", "board_key": b["board_key"], "prev_status": b.get("identity_status"),
            "outcome": decisive.outcome, "tier": decisive.tier, "reason": decisive.reason_code, "method": decisive.method,
            "anchor_kind": decisive.anchor_kind, "anchor_url": decisive.anchor_url[:200],
            "domain": decisive.official_domain, "evidence_page": decisive.evidence.get("page_url"),
            "new_status": st.get("identity_status", b.get("identity_status")),
            "next_attempt_at": iso(st["identity_next_attempt_at"]) if st.get("identity_next_attempt_at") else None,
            "employer_id": employer_id or decisive.employer_id, "conflicts": decisive.conflicts[:3],
            "attempts": [f"{a.method}:{a.outcome}:{a.reason_code}" for a in made],
            "requests": sum(a.requests for a in made), "bytes": sum(a.bytes for a in made),
            "pages": sum(len(a.pages) for a in made), "uk_relevant": int(b.get("priority_vacancies") or 0) + int(b.get("review_vacancies") or 0),
        })
    summary["queue_remaining"]["boards"] = max(0, len(queue) - processed)
    summary["rate_limit_events"] = len(session.rate_limit_events)
    summary.update(outcomes=dict(outcomes), reasons=dict(reasons), tiers=dict(tiers), methods=dict(methods),
                   scan_outcomes=dict(scan_outcomes), requests_made=budget.requests, bytes_read=budget.bytes)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Bounded M2 identity verification (never activates or pauses sources)")
    parser.add_argument("--dry-run", action="store_true", help="Shadow mode: READ ONLY transaction, no writes")
    parser.add_argument("--max-attempts", type=int, default=40)
    parser.add_argument("--max-requests", type=int, default=200)
    parser.add_argument("--max-bytes", type=int, default=24 * 1024 * 1024)
    parser.add_argument("--max-scans", type=int, default=30)
    parser.add_argument("--board-keys", default="")
    parser.add_argument("--no-scans", action="store_true")
    parser.add_argument("--details", action="store_true", help="Include per-board results in the output")
    args = parser.parse_args(argv)
    keys = tuple(k.strip() for k in args.board_keys.split(",") if k.strip()) or None
    with connect(DatabaseConfig.from_env()) as conn:
        result = run_identity_cycle(conn, dry_run=args.dry_run, max_attempts=args.max_attempts,
                                    max_requests=args.max_requests, max_bytes=args.max_bytes, max_scans=args.max_scans,
                                    board_keys=keys, include_scans=not args.no_scans)
    if not args.details:
        result.pop("results", None)
    print(json.dumps(result, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
