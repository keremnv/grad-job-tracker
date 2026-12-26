"""PostgreSQL persistence and bounded orchestration for recurring directory discovery.

Manages `jobwatch.discovered_boards` (board-level freshness, deduplication against
`jobwatch.sources`, UK relevance yield, and read-only employer identity evidence)
and feeds discovered UK `priority`/`review` vacancies into `jobwatch.discovery_candidates`
via `jobwatch.postgres.discovery.record_discoveries`.

Never activates `sources`, never modifies `postings`/`posting_versions`, and never
writes owner-curated tables (`leads`, `applications`, `triage`, `calendar_selections`).
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import sys
import time
from urllib.parse import urlsplit

from jobwatch.discovery.directory_discovery import (
    BoardProbeResult,
    DEFAULT_DIRECTORIES,
    DirectoryBoard,
    DiscoveryRateLimitError,
    IdentityCheckResult,
    _hosted_board_url,
    default_http_get,
    fetch_directory,
    probe_ats_board,
    verify_board_identity,
)
from .collection import Processing, iso, safe
from .connection import DatabaseConfig, connect
from .discovery import record_discoveries


def sync_directory_boards(
    conn,
    boards,
    *,
    directory_source: str,
    provenance: dict,
    observed_at: datetime | None = None,
) -> dict:
    """Upsert directory boards into `jobwatch.discovered_boards` and deduplicate against `sources`."""
    from psycopg.types.json import Jsonb

    at = observed_at or datetime.now(timezone.utc)
    iso(at)
    counts = {"total": 0, "inserted": 0, "updated": 0, "already_registered": 0, "unknown_boards": 0}

    with conn.transaction():
        known_sources = {
            (r["provider"], r["board"].lower()): r["id"]
            for r in conn.execute("SELECT id, provider, board FROM jobwatch.sources")
        }
        existing_keys = {
            r["board_key"]: r
            for r in conn.execute(
                "SELECT board_key, company_hint, uk_hint, directory_sources, directory_provenance, "
                "last_directory_seen_at, source_id FROM jobwatch.discovered_boards"
            )
        }
        for item in boards:
            if not isinstance(item, DirectoryBoard):
                raise TypeError("Expected DirectoryBoard instances")
            counts["total"] += 1
            bkey = item.board_key
            source_id = known_sources.get((item.provider, item.board.lower()))
            if source_id is not None:
                counts["already_registered"] += 1
            else:
                counts["unknown_boards"] += 1
            prev = existing_keys.get(bkey)
            if prev is None:
                conn.execute(
                    "INSERT INTO jobwatch.discovered_boards("
                    "board_key, provider, board, company_hint, uk_hint, "
                    "directory_sources, directory_provenance, first_discovered_at, last_directory_seen_at, source_id"
                    ") VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        bkey, item.provider, item.board, safe(item.company_hint), bool(item.uk_hint),
                        [directory_source], Jsonb(safe({directory_source: provenance})), at, at, source_id,
                    ),
                )
                counts["inserted"] += 1
            else:
                srcs = list(dict.fromkeys(list(prev["directory_sources"]) + [directory_source]))
                prov = dict(prev["directory_provenance"] or {})
                prov[directory_source] = safe(provenance)
                last_seen = max(prev["last_directory_seen_at"], at)
                company_hint = prev["company_hint"] or safe(item.company_hint)
                uk_hint = bool(prev["uk_hint"] or item.uk_hint)
                conn.execute(
                    "UPDATE jobwatch.discovered_boards SET "
                    "company_hint=%s, uk_hint=%s, directory_sources=%s, directory_provenance=%s, "
                    "last_directory_seen_at=%s, source_id=coalesce(%s, source_id) "
                    "WHERE board_key=%s",
                    (company_hint, uk_hint, srcs, Jsonb(prov), last_seen, source_id, bkey),
                )
                counts["updated"] += 1
    return counts


def select_probe_batch(
    conn,
    *,
    limit: int = 40,
    providers: tuple[str, ...] = ("greenhouse", "ashby", "lever"),
    uk_hint_quota: int | None = None,
    reprobe_active_days: int = 7,
    reprobe_inactive_days: int = 30,
    now: datetime | None = None,
) -> list[dict]:
    """Select a bounded rotating batch of unmonitored candidate boards for probing.

    Skips all boards linked to an existing `jobwatch.sources` row (monitored,
    candidate, paused, or retired) and respects cooldown windows so dead or
    non-UK boards are not re-probed every run.
    """
    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("Probe batch limit must be 1..500")
    at = now or datetime.now(timezone.utc)
    iso(at)
    active_cutoff = at - timedelta(days=reprobe_active_days)
    inactive_cutoff = at - timedelta(days=reprobe_inactive_days)
    uk_quota = min(limit, max(0, (limit // 2) if uk_hint_quota is None else uk_hint_quota))

    base_where = """
      b.provider = ANY(%s)
      AND b.source_id IS NULL
      AND NOT EXISTS (
        SELECT 1 FROM jobwatch.sources s
        WHERE s.provider = b.provider AND lower(s.board) = lower(b.board)
      )
      AND (
        b.last_probed_at IS NULL
        OR (b.probe_status = 'active_uk_relevant' AND b.last_probed_at < %s)
        OR (b.probe_status IN ('active_non_uk', 'empty', 'error') AND b.last_probed_at < %s)
        OR (b.probe_status = 'dead' AND b.last_probed_at < %s)
      )
    """
    order_clause = """
      ORDER BY
        CASE b.probe_status
          WHEN 'unprobed' THEN 0
          WHEN 'active_uk_relevant' THEN 1
          WHEN 'error' THEN 2
          ELSE 3
        END,
        b.last_probed_at ASC NULLS FIRST,
        b.board_key
    """
    selected: list[dict] = []
    seen: set[str] = set()

    if uk_quota > 0:
        uk_rows = conn.execute(
            "SELECT b.board_key, b.provider, b.board, b.region, b.company_hint, b.uk_hint, "
            "b.probe_status, b.identity_status, b.directory_sources, b.last_etag "
            "FROM jobwatch.discovered_boards b WHERE b.uk_hint = true AND " + base_where + order_clause + " LIMIT %s",
            (list(providers), active_cutoff, inactive_cutoff, inactive_cutoff, uk_quota),
        ).fetchall()
        for r in uk_rows:
            seen.add(r["board_key"])
            selected.append(r)

    remaining = limit - len(selected)
    if remaining > 0:
        more = conn.execute(
            "SELECT b.board_key, b.provider, b.board, b.region, b.company_hint, b.uk_hint, "
            "b.probe_status, b.identity_status, b.directory_sources, b.last_etag "
            "FROM jobwatch.discovered_boards b WHERE " + base_where + order_clause + " LIMIT %s",
            (list(providers), active_cutoff, inactive_cutoff, inactive_cutoff, remaining + len(seen)),
        ).fetchall()
        for r in more:
            if r["board_key"] not in seen and len(selected) < limit:
                seen.add(r["board_key"])
                selected.append(r)
    return selected


def select_probe_batch_prioritized(
    conn,
    *,
    limit: int = 40,
    providers: tuple[str, ...] = ("greenhouse", "ashby", "lever"),
    exploration_ratio: float = 0.60,
    new_board_days: int = 7,
    reprobe_active_days: int = 7,
    reprobe_non_uk_days: int = 30,
    now: datetime | None = None,
) -> list[dict]:
    """Deterministic multi-signal scheduler with anti-starvation exploration budget and exponential backoff.

    Allocates:
    - `exploration_ratio` (default 60%) strictly to `probe_status='unprobed'` boards
      rotated deterministically across providers (`hashtext(board_key)`) so unexplored
      employers are never starved, unique employer recall stays high, and alphabetical
      bias is eliminated.
    - Remaining slots to highest deterministic priority score combining inspectable inputs:
      newly added directory entries, verified official UK identity, historical
      early-career & UK technical yield, UK hints/domains, and staleness since last probe.
    - Exponential failure/dead backoff: `7d * 2^(min(probe_count-1, 3))` (7d -> 14d -> 28d -> 56d),
      and `active_non_uk` backoff `30d` (60d after 2+ probes).
    """
    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("Probe batch limit must be 1..500")
    if not 0.0 <= exploration_ratio <= 1.0:
        raise ValueError("exploration_ratio must be in [0.0, 1.0]")
    at = now or datetime.now(timezone.utc)
    iso(at)
    new_cutoff = at - timedelta(days=new_board_days)
    active_cutoff = at - timedelta(days=reprobe_active_days)
    non_uk_cutoff_1 = at - timedelta(days=reprobe_non_uk_days)
    non_uk_cutoff_2 = at - timedelta(days=reprobe_non_uk_days * 2)

    eligible_where = """
      b.provider = ANY(%s)
      AND b.source_id IS NULL
      AND NOT EXISTS (
        SELECT 1 FROM jobwatch.sources s
        WHERE s.provider = b.provider AND lower(s.board) = lower(b.board)
      )
      AND (
        b.last_probed_at IS NULL
        OR (b.probe_status = 'active_uk_relevant' AND b.last_probed_at < %s)
        OR (b.probe_status IN ('active_non_uk', 'empty') AND b.probe_count < 2 AND b.last_probed_at < %s)
        OR (b.probe_status IN ('active_non_uk', 'empty') AND b.probe_count >= 2 AND b.last_probed_at < %s)
        OR (b.probe_status IN ('dead', 'error') AND b.last_probed_at < (%s - (interval '7 days' * power(2, least(greatest(b.probe_count - 1, 0), 3)))))
      )
    """
    base_params = [list(providers), active_cutoff, non_uk_cutoff_1, non_uk_cutoff_2, at]

    explore_quota = int(round(limit * exploration_ratio))
    selected: list[dict] = []
    seen: set[str] = set()

    # 1. Reserved exploration budget: evenly balanced across providers via deterministic hash rotation.
    if explore_quota > 0 and providers:
        per_prov = max(1, (explore_quota + len(providers) - 1) // len(providers))
        prov_buckets: list[list[dict]] = []
        for prov in providers:
            rows = conn.execute(
                "SELECT b.board_key, b.provider, b.board, b.region, b.company_hint, b.uk_hint, "
                "b.probe_status, b.identity_status, b.directory_sources, b.last_etag, "
                "(b.first_discovered_at >= %s) AS is_new_entry, "
                "'exploration' AS selection_reason "
                "FROM jobwatch.discovered_boards b "
                "WHERE b.provider = %s AND b.source_id IS NULL AND b.last_probed_at IS NULL "
                "AND NOT EXISTS (SELECT 1 FROM jobwatch.sources s WHERE s.provider = b.provider AND lower(s.board) = lower(b.board)) "
                "ORDER BY (b.first_discovered_at >= %s) DESC, abs(hashtext(b.board_key)), b.board_key LIMIT %s",
                (new_cutoff, prov, new_cutoff, per_prov),
            ).fetchall()
            prov_buckets.append(rows)
        # Round-robin across providers up to explore_quota
        idx = 0
        while len(selected) < explore_quota and any(idx < len(bk) for bk in prov_buckets):
            for bk in prov_buckets:
                if idx < len(bk) and len(selected) < explore_quota:
                    r = dict(bk[idx])
                    if r["board_key"] not in seen:
                        r["score_breakdown"] = {"slot": "exploration_reserve", "is_new_entry": bool(r.pop("is_new_entry", False))}
                        seen.add(r["board_key"])
                        selected.append(r)
            idx += 1

    # 2. Priority slots: pending targeted investigations first (explicit request or agent observation
    #    referencing an unprobed board_key), then multi-signal deterministic score.
    remaining = limit - len(selected)
    if remaining > 0:
        targeted_rows = conn.execute(
            "SELECT b.board_key, b.provider, b.board, b.region, b.company_hint, b.uk_hint, "
            "b.probe_status, b.identity_status, b.directory_sources, b.last_etag, "
            "b.investigation_requested_at, b.investigation_requested_by "
            "FROM jobwatch.discovered_boards b "
            "WHERE b.provider = ANY(%s) "
            "  AND b.source_id IS NULL "
            "  AND NOT EXISTS (SELECT 1 FROM jobwatch.sources s WHERE s.provider = b.provider AND lower(s.board) = lower(b.board)) "
            "  AND ("
            "    (b.investigation_requested_at IS NOT NULL AND (b.last_probed_at IS NULL OR b.last_probed_at < b.investigation_requested_at)) "
            "    OR EXISTS ("
            "      SELECT 1 FROM jobwatch.agent_evidence_observations o "
            "      WHERE o.board_key = b.board_key "
            "        AND (b.last_probed_at IS NULL OR b.last_probed_at < o.recorded_at)"
            "    )"
            "  ) "
            "ORDER BY b.investigation_requested_at ASC NULLS LAST, b.board_key "
            "LIMIT %s",
            (list(providers), remaining + len(seen)),
        ).fetchall()
        for raw_row in targeted_rows:
            r = dict(raw_row)
            if r["board_key"] not in seen and len(selected) < limit:
                req_at = r.pop("investigation_requested_at", None)
                req_by = r.pop("investigation_requested_by", None)
                r["selection_reason"] = "targeted_investigation"
                r["score_breakdown"] = {
                    "slot": "targeted_investigation",
                    "explicit_request": req_at is not None,
                    "requested_by": req_by,
                }
                seen.add(r["board_key"])
                selected.append(r)

    remaining = limit - len(selected)
    if remaining > 0:
        prio_rows = conn.execute(
            "SELECT b.board_key, b.provider, b.board, b.region, b.company_hint, b.uk_hint, "
            "b.probe_status, b.identity_status, b.directory_sources, b.last_etag, "
            "CASE WHEN b.first_discovered_at >= %s THEN 30 ELSE 0 END AS s_new, "
            "CASE WHEN b.identity_status = 'verified_official_link' THEN 25 ELSE 0 END AS s_verified, "
            "(b.priority_vacancies * 20) AS s_priority_yield, "
            "(least(b.review_vacancies, 10) * 5) AS s_review_yield, "
            "CASE WHEN b.uk_hint THEN 20 ELSE 0 END AS s_uk_hint, "
            "CASE WHEN b.uk_vacancies > 0 THEN 15 ELSE 0 END AS s_uk_vacancies, "
            "CASE WHEN b.official_website ~* '\\.co\\.uk(/|$)|\\.uk(/|$)' THEN 20 ELSE 0 END AS s_uk_domain, "
            "CASE WHEN b.last_probed_at IS NULL THEN 10 "
            "     ELSE least(greatest(floor(extract(epoch from (%s - b.last_probed_at)) / 86400)::int, 0), 60) END AS s_staleness "
            "FROM jobwatch.discovered_boards b WHERE " + eligible_where +
            " ORDER BY ("
            "  CASE WHEN b.first_discovered_at >= %s THEN 30 ELSE 0 END"
            " + CASE WHEN b.identity_status = 'verified_official_link' THEN 25 ELSE 0 END"
            " + (b.priority_vacancies * 20)"
            " + (least(b.review_vacancies, 10) * 5)"
            " + CASE WHEN b.uk_hint THEN 20 ELSE 0 END"
            " + CASE WHEN b.uk_vacancies > 0 THEN 15 ELSE 0 END"
            " + CASE WHEN b.official_website ~* '\\.co\\.uk(/|$)|\\.uk(/|$)' THEN 20 ELSE 0 END"
            " + CASE WHEN b.last_probed_at IS NULL THEN 10 ELSE least(greatest(floor(extract(epoch from (%s - b.last_probed_at)) / 86400)::int, 0), 60) END"
            ") DESC, abs(hashtext(b.board_key)), b.board_key LIMIT %s",
            [new_cutoff, at, *base_params, new_cutoff, at, remaining + len(seen)],
        ).fetchall()
        for raw_row in prio_rows:
            r = dict(raw_row)
            if r["board_key"] not in seen and len(selected) < limit:
                breakdown = {
                    k[2:]: int(r.pop(k))
                    for k in ("s_new", "s_verified", "s_priority_yield", "s_review_yield",
                              "s_uk_hint", "s_uk_vacancies", "s_uk_domain", "s_staleness")
                }
                r["priority_score"] = sum(breakdown.values())
                r["selection_reason"] = "priority"
                r["score_breakdown"] = breakdown
                seen.add(r["board_key"])
                selected.append(r)
    return selected


def _interleave_by_provider(batch: list[dict]) -> list[dict]:
    """Rotate probes across providers so per-provider spacing (e.g. Lever 1s) overlaps naturally."""
    buckets: dict[str, list[dict]] = {}
    order: list[str] = []
    for row in batch:
        prov = row["provider"]
        if prov not in buckets:
            buckets[prov] = []
            order.append(prov)
        buckets[prov].append(row)
    out: list[dict] = []
    idx = 0
    while len(out) < len(batch):
        progressed = False
        for prov in order:
            if idx < len(buckets[prov]):
                out.append(buckets[prov][idx])
                progressed = True
        if not progressed:
            break
        idx += 1
    return out


def _save_identity(conn, probe, identity, at):
    """One writer for identity results, whichever check produced them."""
    if identity and identity.status != "not_checked" and conn.execute(
            "SELECT 1 FROM jobwatch.discovered_boards WHERE board_key=%s", (probe.board_key,)).fetchone():
        from .source_registration import StaleIdentityCheck, save_identity
        try:
            save_identity(conn, probe.board_key, (probe.provider, probe.board, probe.region),
                          replace(identity, checked_at=at.isoformat(), evidence=safe(identity.evidence),
                                  official_website=safe(identity.official_website), careers_url=safe(identity.careers_url)))
        except StaleIdentityCheck:
            pass  # somebody checked this board while the run was busy; the newer result stands


def record_board_probe(
    conn,
    probe: BoardProbeResult,
    *,
    identity: IdentityCheckResult | None = None,
    observed_at: datetime | None = None,
    processing: Processing = Processing(),
) -> dict:
    """Persist board-level probe metrics, ETag cache, identity check, and UK candidate vacancies."""
    at = observed_at or datetime.now(timezone.utc)
    iso(at)
    with conn.transaction():
        src = conn.execute(
            "SELECT id FROM jobwatch.sources WHERE provider=%s AND lower(board)=lower(%s)",
            (probe.provider, probe.board),
        ).fetchone()
        source_id = src["id"] if src else None
        if probe.not_modified:
            # HTTP 304 Not Modified: keep existing probe_status, vacancy counts, and ETag intact.
            conn.execute(
                "UPDATE jobwatch.discovered_boards SET "
                "last_probed_at=%s, last_304_at=%s, probe_count=probe_count+1, "
                "http_status=304, source_id=coalesce(%s, source_id) "
                "WHERE board_key=%s",
                (at, at, source_id, probe.board_key),
            )
            _save_identity(conn, probe, identity, at)
            return {
                "board_key": probe.board_key,
                "probe_status": "unchanged_304",
                "candidates": {"inserted": 0, "updated": 0, "linked": 0, "verified": 0},
            }

        # A probe's own guess at the website, or another region in its job links, must not detach a
        # verified board from the evidence it was verified with. `save_identity` keeps that evidence.
        known = conn.execute("SELECT region, identity_status FROM jobwatch.discovered_boards WHERE board_key=%s FOR UPDATE",
                             (probe.board_key,)).fetchone()
        proven = bool(known) and known["identity_status"] == "verified_official_link"
        region = known["region"] if proven and not (identity and identity.status == "verified_official_link") else probe.region
        etag_val = safe(probe.etag or "")[:256]

        conn.execute(
            "UPDATE jobwatch.discovered_boards SET "
            "region=%s, company_hint=coalesce(nullif(%s,''), company_hint), "
            "official_website=coalesce(nullif(%s,''), official_website), "
            "last_probed_at=%s, probe_count=probe_count+1, probe_status=%s, http_status=%s, "
            "last_etag=coalesce(nullif(%s,''), last_etag), "
            "total_vacancies=%s, uk_vacancies=%s, priority_vacancies=%s, review_vacancies=%s, "
            "custom_host_urls=%s, probe_truncated=%s, "
            "source_id=coalesce(%s, source_id) "
            "WHERE board_key=%s",
            (
                region, safe(probe.company_name), "" if proven else safe(probe.hosted_website),
                at, probe.probe_status, probe.http_status, etag_val,
                probe.total_vacancies, probe.uk_vacancies, probe.priority_vacancies, probe.review_vacancies,
                probe.custom_host_urls, bool(probe.truncated_lever_page),
                source_id, probe.board_key,
            ),
        )
        if region == probe.region:  # otherwise the check was about another board address
            _save_identity(conn, probe, identity, at)

    vac_counts = {"inserted": 0, "updated": 0, "linked": 0, "verified": 0}
    if probe.vacancies:
        vac_counts = record_discoveries(conn, probe.vacancies, observed_at=at, processing=processing)
    return {"board_key": probe.board_key, "probe_status": probe.probe_status, "candidates": vac_counts}


def _host_of(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower() if url else ""
    except ValueError:
        return ""


PROVIDER_MIN_DELAY_S: dict[str, float] = {
    "greenhouse": 0.25,
    "ashby": 0.25,
    "lever": 1.0,  # api.lever.co/robots.txt & api.eu.lever.co/robots.txt: Crawl-delay: 1
}


def request_board_investigation(
    conn,
    board_keys: list[str] | tuple[str, ...],
    *,
    requested_by: str,
    reason: str = "",
    requested_at: datetime | None = None,
) -> dict:
    """Flag existing `discovered_boards` rows for prioritized probing without activating sources."""
    if not isinstance(requested_by, str) or not requested_by.strip():
        raise ValueError("requested_by must be non-empty")
    keys = [k.strip().lower() for k in board_keys if isinstance(k, str) and k.strip()]
    if not keys or len(keys) > 100:
        raise ValueError("board_keys must contain 1..100 board_key strings")
    at = requested_at or datetime.now(timezone.utc)
    iso(at)
    with conn.transaction():
        rows = conn.execute(
            "UPDATE jobwatch.discovered_boards "
            "SET investigation_requested_at = %s, investigation_requested_by = %s, investigation_reason = %s "
            "WHERE lower(board_key) = ANY(%s) AND source_id IS NULL "
            "RETURNING board_key",
            (at, safe(requested_by.strip())[:128], safe((reason or "").strip())[:500], keys),
        ).fetchall()
    updated = [r["board_key"] for r in rows]
    missing = sorted(set(keys) - {k.lower() for k in updated})
    return {"requested": updated, "not_found_or_monitored": missing, "requested_at": iso(at)}


def run_discovery_cycle(
    conn,
    *,
    refresh_directories: bool = True,
    probe_boards: bool = True,
    providers: tuple[str, ...] = ("greenhouse", "ashby", "lever"),
    board_keys: tuple[str, ...] | None = None,
    directory_urls: dict[str, str] | None = None,
    scheduler: str = "prioritized",
    exploration_ratio: float = 0.60,
    max_boards: int = 40,
    max_requests: int = 80,
    max_bytes: int = 32 * 1024 * 1024,
    verify_identity_limit: int = 8,
    uk_hint_quota: int | None = None,
    delay_s: float = 0.5,
    retry_after_max_wait_s: float = 30.0,
    auto_steady_state: bool = False,
    steady_state_unprobed_threshold: int = 500,
    steady_state_unprobed_pct: float = 0.05,
    steady_state_max_boards: int = 20,
    steady_state_exploration_ratio: float = 0.40,
    get_bytes=default_http_get,
    pause=time.sleep,
    now: datetime | None = None,
    processing: Processing = Processing(),
) -> dict:
    """Execute one bounded recurring directory discovery cycle without activating any sources."""
    if scheduler not in ("prioritized", "fifo"):
        raise ValueError("scheduler must be 'prioritized' or 'fifo'")
    t0 = time.monotonic()
    at = now or datetime.now(timezone.utc)
    iso(at)
    summary = {
        "started_at": iso(at),
        "providers": list(providers),
        "scheduler": scheduler,
        "discovery_phase": "backfill",
        "effective_max_boards": max_boards,
        "exploration_ratio": exploration_ratio if scheduler == "prioritized" else None,
        "total_directory_boards": 0,
        "unprobed_remaining": 0,
        "locked_by_concurrent_run": False,
        "selection_reasons": {},
        "provider_probes": {},
        "directories": {},
        "boards_probed": 0,
        "unique_boards_newly_probed": 0,
        "unique_employers_with_uk_relevant": 0,
        "conditional_304_hits": 0,
        "status_counts": {},
        "candidates_inserted": 0,
        "candidates_updated": 0,
        "priority_vacancies": 0,
        "review_vacancies": 0,
        "identity_checks": {},
        "identity_rate_limited": 0,
        "rate_limit_events": 0,
        "retry_after_waits": 0,
        "rate_limited_providers": {},
        "truncated_pages": 0,
        "requests_made": 0,
        "bytes_read": 0,
        "halted_reason": None,
        "elapsed_s": 0.0,
    }

    lock_acquired = False
    if probe_boards:
        lock_acquired = bool(
            conn.execute(
                "SELECT pg_try_advisory_lock(hashtextextended('jobwatch.discover-probe', 0)) AS ok"
            ).fetchone()["ok"]
        )
        if not lock_acquired:
            summary["locked_by_concurrent_run"] = True
            summary["halted_reason"] = "locked_by_concurrent_run"
            summary["elapsed_s"] = round(time.monotonic() - t0, 2)
            return summary

    try:
        if refresh_directories:
            for provider in providers:
                if summary["requests_made"] >= max_requests:
                    summary["halted_reason"] = "max_requests_reached"
                    break
                url = (directory_urls or {}).get(provider)
                try:
                    ref = fetch_directory(provider, url=url, get_bytes=get_bytes, now=at)
                except DiscoveryRateLimitError:
                    summary["halted_reason"] = "rate_limited_429"
                    break
                summary["requests_made"] += 1
                summary["bytes_read"] += ref.bytes_read
                sync_counts = sync_directory_boards(
                    conn,
                    ref.boards,
                    directory_source=ref.directory_source,
                    provenance={"url": ref.directory_url, "sha256": ref.sha256, "bytes": ref.bytes_read, "fetched_at": ref.fetched_at},
                    observed_at=at,
                )
                summary["directories"][provider] = {**sync_counts, "sha256": ref.sha256, "skipped_invalid": ref.skipped_invalid}

        if probe_boards and not summary["halted_reason"]:
            backlog = conn.execute(
                "SELECT count(*)::int AS total, "
                "count(*) FILTER (WHERE last_probed_at IS NULL)::int AS unprobed "
                "FROM jobwatch.discovered_boards "
                "WHERE provider = ANY(%s) AND source_id IS NULL",
                (list(providers),),
            ).fetchone()
            total_boards = int(backlog["total"] or 0)
            unprobed_boards = int(backlog["unprobed"] or 0)
            summary["total_directory_boards"] = total_boards
            summary["unprobed_remaining"] = unprobed_boards

            effective_max_boards = max_boards
            effective_exploration_ratio = exploration_ratio
            if (
                auto_steady_state
                and not board_keys
                and total_boards > 0
                and unprobed_boards < steady_state_unprobed_threshold
                and (unprobed_boards / total_boards) < steady_state_unprobed_pct
            ):
                summary["discovery_phase"] = "steady_state"
                effective_max_boards = min(max_boards, steady_state_max_boards)
                effective_exploration_ratio = steady_state_exploration_ratio
            else:
                summary["discovery_phase"] = "backfill"
            summary["effective_max_boards"] = effective_max_boards
            if scheduler == "prioritized":
                summary["exploration_ratio"] = effective_exploration_ratio

            if board_keys:
                wanted = [k.strip().lower() for k in board_keys if k and k.strip()]
                batch = [
                    {**dict(r), "selection_reason": "explicit_target"}
                    for r in conn.execute(
                        "SELECT b.board_key, b.provider, b.board, b.region, b.company_hint, b.uk_hint, "
                        "b.probe_status, b.identity_status, b.directory_sources, b.last_etag "
                        "FROM jobwatch.discovered_boards b "
                        "WHERE lower(b.board_key) = ANY(%s) "
                        "ORDER BY b.board_key LIMIT %s",
                        (wanted, effective_max_boards),
                    ).fetchall()
                ]
            elif scheduler == "prioritized":
                batch = select_probe_batch_prioritized(
                    conn, limit=effective_max_boards, providers=providers,
                    exploration_ratio=effective_exploration_ratio, now=at,
                )
            else:
                batch = select_probe_batch(
                    conn, limit=effective_max_boards, providers=providers,
                    uk_hint_quota=uk_hint_quota, now=at,
                )
            batch = _interleave_by_provider(batch)
            id_checks_done = 0
            last_provider_ts: dict[str, float] = {}
            uk_relevant_boards: set[str] = set()
            # HTTP 429 handling is scoped to the host that sent it: a rate-limited provider API is
            # skipped for the rest of this run (after at most one bounded Retry-After wait), while
            # other providers continue; a rate-limited identity host only skips identity checks.
            batch_providers = {r["provider"] for r in batch}
            limited_providers: set[str] = set()
            retried_providers: set[str] = set()
            from .identity_history import cool_down, cooling_hosts, due
            from .source_registration import known_websites
            limited_identity_hosts: set[str] = cooling_hosts(conn, at)
            websites = known_websites(conn)
            for idx, row in enumerate(batch):
                if summary["requests_made"] >= max_requests:
                    summary["halted_reason"] = "max_requests_reached"
                    break
                if summary["bytes_read"] >= max_bytes:
                    summary["halted_reason"] = "max_bytes_reached"
                    break
                prov_name = row["provider"]
                if prov_name in limited_providers:
                    rl = summary["rate_limited_providers"]
                    rl[prov_name] = rl.get(prov_name, 0) + 1
                    continue
                min_gap = max(delay_s, PROVIDER_MIN_DELAY_S.get(prov_name, 0.0)) if delay_s > 0 else 0.0
                if min_gap > 0:
                    if prov_name in last_provider_ts:
                        wait_s = min_gap - (time.monotonic() - last_provider_ts[prov_name])
                        if wait_s > 0:
                            pause(wait_s)
                    elif idx > 0 and delay_s > 0:
                        pause(delay_s)
                last_provider_ts[prov_name] = time.monotonic()
                reason = row.get("selection_reason") or "fifo"
                summary["selection_reasons"][reason] = summary["selection_reasons"].get(reason, 0) + 1
                summary["provider_probes"][row["provider"]] = summary["provider_probes"].get(row["provider"], 0) + 1
                dir_src = (row["directory_sources"] or ["ats_directory"])[0]
                probe = None
                while probe is None:
                    try:
                        probe = probe_ats_board(
                            row["provider"],
                            row["board"],
                            company_hint=row["company_hint"],
                            directory_source=dir_src,
                            cached_etag=row.get("last_etag") or "",
                            get_bytes=get_bytes,
                            now=at,
                        )
                    except DiscoveryRateLimitError as exc:
                        summary["rate_limit_events"] += 1
                        summary["requests_made"] += 1
                        wait = exc.retry_after
                        if (
                            prov_name not in retried_providers
                            and wait is not None
                            and wait <= retry_after_max_wait_s
                            and summary["requests_made"] < max_requests
                        ):
                            retried_providers.add(prov_name)
                            summary["retry_after_waits"] += 1
                            pause(wait)
                            continue
                        limited_providers.add(prov_name)
                        rl = summary["rate_limited_providers"]
                        rl[prov_name] = rl.get(prov_name, 0) + 1
                        break
                if probe is None:
                    if limited_providers >= batch_providers:
                        summary["halted_reason"] = "rate_limited_429"
                        break
                    continue
                summary["requests_made"] += probe.requests_made
                summary["bytes_read"] += probe.bytes_read
                summary["boards_probed"] += 1
                if row.get("probe_status") == "unprobed":
                    summary["unique_boards_newly_probed"] += 1
                if probe.not_modified:
                    summary["conditional_304_hits"] += 1
                    probe = replace(probe, region=row["region"])  # an empty answer cannot tell the region
                if probe.probe_status == "active_uk_relevant":
                    uk_relevant_boards.add(probe.board_key)
                if probe.truncated_lever_page:
                    summary["truncated_pages"] += 1
                summary["status_counts"][probe.probe_status] = summary["status_counts"].get(probe.probe_status, 0) + 1
                summary["priority_vacancies"] += probe.priority_vacancies
                summary["review_vacancies"] += probe.review_vacancies

                identity = None
                identity_hosts = {
                    h for h in (
                        _host_of(_hosted_board_url(probe.provider, probe.board, probe.region)),
                        _host_of(probe.hosted_website),
                    ) if h
                }
                # An unchanged feed answers 304 without details; a recheck that is due must not wait for the feed to change.
                relevant = row["probe_status"] if probe.not_modified else probe.probe_status
                if (
                    relevant == "active_uk_relevant"
                    and not (probe.not_modified and row["identity_status"] == "not_checked")
                    and id_checks_done < verify_identity_limit
                    and summary["requests_made"] + 2 <= max_requests
                    and not (identity_hosts & limited_identity_hosts)
                    and due(conn, row, at)
                ):
                    if delay_s > 0:
                        pause(delay_s)
                    try:
                        identity = verify_board_identity(
                            probe.provider,
                            probe.board,
                            region=probe.region,
                            hosted_website=probe.hosted_website,
                            sample_posting_id=probe.sample_posting_id,
                            company_hint=probe.company_name or row["company_hint"],
                            known_websites=websites,
                            get_bytes=get_bytes,
                            now=at,
                        )
                    except DiscoveryRateLimitError as exc:
                        # Identity stays `not_checked`, so a later run retries it; probing continues.
                        summary["identity_rate_limited"] += 1
                        summary["requests_made"] += 1
                        if exc.host:
                            limited_identity_hosts.add(exc.host)
                            cool_down(conn, exc.host, exc.retry_after, at)
                        identity = None
                    else:
                        id_checks_done += 1
                        summary["requests_made"] += identity.requests_made
                        summary["bytes_read"] += identity.bytes_read
                        summary["identity_checks"][identity.status] = summary["identity_checks"].get(identity.status, 0) + 1

                rec = record_board_probe(conn, probe, identity=identity, observed_at=at, processing=processing)
                summary["candidates_inserted"] += rec["candidates"]["inserted"]
                summary["candidates_updated"] += rec["candidates"]["updated"]

            summary["unique_employers_with_uk_relevant"] = len(uk_relevant_boards)
            summary["unprobed_remaining"] = max(0, unprobed_boards - summary["unique_boards_newly_probed"])
    finally:
        if lock_acquired:
            try:
                conn.execute("SELECT pg_advisory_unlock(hashtextextended('jobwatch.discover-probe', 0))")
            except Exception:
                pass

    summary["elapsed_s"] = round(time.monotonic() - t0, 2)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description="Bounded recurring ATS directory discovery (never activates sources)")
    parser.add_argument("--providers", default="greenhouse,ashby,lever")
    parser.add_argument("--scheduler", choices=("prioritized", "fifo"), default="prioritized")
    parser.add_argument("--exploration-ratio", type=float, default=0.60)
    parser.add_argument("--max-boards", type=int, default=40)
    parser.add_argument("--max-requests", type=int, default=80)
    parser.add_argument("--max-bytes", type=int, default=32 * 1024 * 1024)
    parser.add_argument("--verify-limit", type=int, default=8)
    parser.add_argument("--delay", type=float, default=0.5)
    parser.add_argument("--retry-after-max-wait", type=float, default=30.0,
                        help="Wait at most this many seconds once per provider when a 429 carries Retry-After")
    parser.add_argument("--auto-steady-state", action="store_true",
                        help="Automatically reduce budget to steady-state once unprobed backlog < 500 and < 5%%")
    parser.add_argument("--steady-state-max-boards", type=int, default=20)
    parser.add_argument("--steady-state-exploration-ratio", type=float, default=0.40)
    parser.add_argument("--no-refresh", action="store_true")
    parser.add_argument("--refresh-only", action="store_true")
    parser.add_argument("--board-keys", default="", help="Comma-separated discovered_boards board_keys for controlled targeted probing")
    args = parser.parse_args(argv)
    if args.no_refresh and args.refresh_only:
        parser.error("Cannot combine --no-refresh and --refresh-only")
    providers = tuple(p.strip() for p in args.providers.split(",") if p.strip())
    target_keys = tuple(k.strip() for k in args.board_keys.split(",") if k.strip()) or None
    cfg = DatabaseConfig.from_env()
    with connect(cfg) as conn:
        result = run_discovery_cycle(
            conn,
            refresh_directories=not args.no_refresh,
            probe_boards=not args.refresh_only,
            providers=providers,
            board_keys=target_keys,
            scheduler=args.scheduler,
            exploration_ratio=args.exploration_ratio,
            max_boards=args.max_boards,
            max_requests=args.max_requests,
            max_bytes=args.max_bytes,
            verify_identity_limit=args.verify_limit,
            delay_s=args.delay,
            retry_after_max_wait_s=args.retry_after_max_wait,
            auto_steady_state=args.auto_steady_state,
            steady_state_max_boards=args.steady_state_max_boards,
            steady_state_exploration_ratio=args.steady_state_exploration_ratio,
        )
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
