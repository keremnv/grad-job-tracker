"""Shared MCP schema hardening helpers (optional mcp/pydantic dependency only)."""
from __future__ import annotations

from pydantic import ConfigDict


def harden_tool_schemas(mcp) -> None:
    """Enforce ``extra='forbid'`` on every registered FastMCP tool argument model.

    FastMCP's default ``ArgModelBase`` leaves Pydantic's ``extra='ignore'``, which
    silently drops misspelled or unsupported tool parameters (for example
    ``params`` instead of ``parameters`` or ``search_scope`` instead of
    ``scope``). Rebuilding each tool's argument model with ``extra='forbid'``
    both advertises ``additionalProperties: false`` in ``tools/list`` JSON
    schemas and rejects unknown parameters at call time.
    """
    for tool in mcp._tool_manager.list_tools():
        arg_model = tool.fn_metadata.arg_model
        arg_model.model_config = ConfigDict(
            **(arg_model.model_config or {}),
            extra='forbid',
        )
        arg_model.model_rebuild(force=True)
        tool.parameters = arg_model.model_json_schema(by_alias=True)
