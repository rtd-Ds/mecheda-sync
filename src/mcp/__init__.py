"""MCP Server wrapper exposing MechEDA-Sync deterministic tools to AI agents.

Import lazily (``from mecheda.mcp.server import create_mcp_server``) so that
``python -m mecheda.mcp.server`` runs without double-import side effects.
"""

from __future__ import annotations

from typing import Any

__all__ = ["create_mcp_server"]


def create_mcp_server() -> Any:
    from mecheda.mcp.server import create_mcp_server as _factory

    return _factory()
