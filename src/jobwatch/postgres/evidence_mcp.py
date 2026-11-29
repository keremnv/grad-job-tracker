"""Narrow public evidence-ingestion MCP adapter (isolated; no SQL/owner/collector tools).

Strictly preserves client write confirmation (`readOnlyHint=False`), separates public
evidence submission from owner decisions, and performs zero outbound network fetches.
"""
import argparse
import asyncio
import json
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, StrictInt, StrictStr

from .evidence_tools import EvidenceTools
from .mcp_common import harden_tool_schemas


def server(core: EvidenceTools | None = None, *, port: int = 8767):
    from mcp.server.fastmcp import FastMCP
    from mcp.types import CallToolResult, TextContent, ToolAnnotations

    core = core or EvidenceTools()
    mcp = FastMCP(
        "Graduate Job Watch public evidence ingestion",
        host="127.0.0.1",
        port=port,
        stateless_http=True,
        json_response=True,
        log_level="WARNING",
        max_request_body_size=65536,
        max_sessions=3,
        instructions=(
            "Narrow public evidence ingestion only. Every submission is recorded as an untrusted "
            "agent observation with authenticated provenance and transactional rate budgets, and "
            "requires explicit client user confirmation. Never submit private owner notes, personal "
            "suitability judgments, or fabricated dates. Independent corroboration runs asynchronously "
            "in a separate network-isolated worker; submissions never modify applications, triage, "
            "verifications, or calendar selections."
        ),
    )
    # Explicitly declare readOnlyHint=False so MCP clients enforce user confirmation on every write.
    write_hints = ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )

    async def invoke(name: str, arguments: dict[str, Any]) -> CallToolResult:
        result = await asyncio.to_thread(core.call, name, arguments)
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(result, ensure_ascii=True))],
            structuredContent=result,
            isError=not result["ok"],
        )

    @mcp.tool(
        annotations=write_hints,
        description=(
            "Submit one bounded public evidence observation (kind: deadline_wording, posting_evidence, "
            "source_identity, official_source_link, or new_vacancy) from a public https:// URL. "
            "Supply exact observed_wording quoted verbatim from the official source and an idempotency_key "
            "(8..128 chars) so retries do not duplicate rows or budget. For deadline_wording, supply "
            "posting_key/candidate_key/lead_key and optional explicit ISO candidate_deadline_date (YYYY-MM-DD) "
            "only when stated verbatim. For source_identity or official_source_link referencing an unprobed "
            "discovered board, supply board_key to prioritize bounded discovery probing without activating it. "
            "Requires explicit user confirmation; never alters owner decisions or calendar selections."
        ),
    )
    async def submit_public_observation(
        kind: Annotated[Literal["deadline_wording", "posting_evidence", "source_identity", "official_source_link", "new_vacancy"],
                        Field(description="Observation category.")],
        logical_contributor: Annotated[StrictStr, Field(min_length=3, max_length=128,
                                                        description="Stable contributor identifier (3..128 chars, e.g. 'chatgpt-research').")],
        source_url: Annotated[StrictStr, Field(min_length=1, max_length=2048,
                                               description="Public https:// URL (port 443, public FQDN) where the evidence was observed.")],
        claim_summary: Annotated[StrictStr, Field(min_length=3, max_length=500,
                                                  description="Concise factual summary of the observed claim (3..500 chars).")],
        observed_at: Annotated[StrictStr | None, Field(description="Optional timezone-aware ISO-8601 observation timestamp (e.g. '2026-11-29T12:00:00Z'); omit/null for current UTC time.")] = None,
        claimed_actor: Annotated[StrictStr | None, Field(max_length=128, description="Optional actor label (max 128 chars).")] = None,
        observed_wording: Annotated[StrictStr | None, Field(max_length=4000, description="Exact verbatim quote from the official source page (max 4000 chars).")] = None,
        candidate_deadline_date: Annotated[StrictStr | None, Field(description="Optional explicit ISO date (YYYY-MM-DD) ONLY when stated verbatim on the source page.")] = None,
        posting_key: Annotated[StrictStr | None, Field(description="Optional monitored posting_key (jobwatch.postings) this observation refers to.")] = None,
        candidate_key: Annotated[StrictStr | None, Field(description="Optional discovery candidate_key (jobwatch.discovery_candidates) this observation refers to.")] = None,
        board_key: Annotated[StrictStr | None, Field(description="Optional discovered board_key (jobwatch.discovered_boards) to prioritize bounded probing.")] = None,
        source_id: Annotated[StrictInt | None, Field(ge=1, description="Optional positive integer source_id (jobwatch.sources).")] = None,
        lead_key: Annotated[StrictStr | None, Field(description="Optional lead_key (jobwatch.leads).")] = None,
        payload: Annotated[dict[str, Any] | None, Field(description="Optional bounded JSON metadata object (<= 8 KiB serialized).")] = None,
        idempotency_key: Annotated[StrictStr | None, Field(description="Optional caller idempotency key (8..128 chars) so retries replay safely without extra budget.")] = None,
    ) -> CallToolResult:
        return await invoke(
            "submit_public_observation",
            {
                "kind": kind,
                "logical_contributor": logical_contributor,
                "source_url": source_url,
                "claim_summary": claim_summary,
                "observed_at": observed_at,
                "claimed_actor": claimed_actor or "",
                "observed_wording": observed_wording or "",
                "candidate_deadline_date": candidate_deadline_date,
                "posting_key": posting_key,
                "candidate_key": candidate_key,
                "board_key": board_key,
                "source_id": source_id,
                "lead_key": lead_key,
                "payload": payload,
                "idempotency_key": idempotency_key,
            },
        )

    @mcp.tool(
        annotations=write_hints,
        description=(
            "Submit an externally discovered public vacancy (e.g., from an unsupported or custom careers portal "
            "such as Google/DeepMind, Revolut, or a direct employer site) into discovery_candidates + "
            "agent_evidence_observations atomically. Candidate enters marked unscreened-agent-submission until "
            "independently corroborated by the isolated worker and deterministically screened. Never accepts "
            "caller screening verdicts or activates monitored sources. Requires explicit user confirmation."
        ),
    )
    async def submit_public_vacancy(
        logical_contributor: Annotated[StrictStr, Field(min_length=3, max_length=128,
                                                        description="Stable contributor identifier (3..128 chars, e.g. 'chatgpt-research').")],
        company: Annotated[StrictStr, Field(min_length=1, max_length=256, description="Employer name as shown on the official vacancy page.")],
        title: Annotated[StrictStr, Field(min_length=1, max_length=512, description="Vacancy title as shown on the official vacancy page.")],
        posting_url: Annotated[StrictStr, Field(min_length=1, max_length=2048, description="Public https:// URL (port 443, public FQDN) of the official vacancy page.")],
        observed_at: Annotated[StrictStr | None, Field(description="Optional timezone-aware ISO-8601 observation timestamp; omit/null for current UTC time.")] = None,
        claimed_actor: Annotated[StrictStr | None, Field(max_length=128, description="Optional actor label (max 128 chars).")] = None,
        location_text: Annotated[StrictStr | None, Field(description="Optional location wording observed on the vacancy page.")] = None,
        country: Annotated[StrictStr | None, Field(description="Optional primary ISO country code (e.g. 'GB').")] = None,
        countries: Annotated[list[StrictStr] | None, Field(description="Optional list of ISO country codes (e.g. ['GB']).")] = None,
        description_text: Annotated[StrictStr | None, Field(description="Optional complete vacancy description text (required when evidence_completeness='complete').")] = None,
        description_excerpt: Annotated[StrictStr | None, Field(max_length=2500, description="Optional bounded excerpt (max 2500 chars) when full description cannot be retained.")] = None,
        evidence_completeness: Annotated[Literal["complete", "partial", "truncated", "unavailable"],
                                         Field(description="Fidelity of captured description: 'complete' (default, requires description_text), 'partial', 'truncated', or 'unavailable'.")] = "complete",
        evidence_retention_policy: Annotated[Literal["complete_public_ats", "excerpt_only_terms_restricted", "metadata_only"],
                                             Field(description="Retention policy: 'complete_public_ats' (default), 'excerpt_only_terms_restricted', or 'metadata_only'.")] = "complete_public_ats",
        provider: Annotated[StrictStr, Field(min_length=1, max_length=64, description="ATS/source provider label (default 'other').")] = "other",
        board: Annotated[StrictStr | None, Field(description="Optional ATS board slug if known.")] = None,
        native_id: Annotated[StrictStr | None, Field(description="Optional provider-native vacancy ID if known.")] = None,
        claim_summary: Annotated[StrictStr | None, Field(description="Optional concise summary of the vacancy observation (3..500 chars).")] = None,
        payload: Annotated[dict[str, Any] | None, Field(description="Optional bounded JSON metadata object (<= 8 KiB serialized).")] = None,
        idempotency_key: Annotated[StrictStr | None, Field(description="Optional caller idempotency key (8..128 chars) so retries replay safely without extra budget.")] = None,
    ) -> CallToolResult:
        return await invoke(
            "submit_public_vacancy",
            {
                "logical_contributor": logical_contributor,
                "company": company,
                "title": title,
                "posting_url": posting_url,
                "observed_at": observed_at,
                "claimed_actor": claimed_actor or "",
                "location_text": location_text or "",
                "country": country or "",
                "countries": countries,
                "description_text": description_text,
                "description_excerpt": description_excerpt or "",
                "evidence_completeness": evidence_completeness,
                "evidence_retention_policy": evidence_retention_policy,
                "provider": provider,
                "board": board,
                "native_id": native_id,
                "claim_summary": claim_summary,
                "payload": payload,
                "idempotency_key": idempotency_key,
            },
        )

    harden_tool_schemas(mcp)
    return mcp


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    parser.add_argument("--unix-socket", type=Path)
    parser.add_argument("--port", type=int, default=8767)
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("Invalid port")
    mcp = server(port=args.port)
    if args.unix_socket:
        if args.transport != "streamable-http":
            parser.error("Unix socket requires streamable-http")
        from .unix_mcp import run

        run(mcp, args.unix_socket)
    else:
        mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
