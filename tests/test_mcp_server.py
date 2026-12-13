"""In-memory integration tests for the MechEDA-Sync MCP Server (MCP SDK 2.x)."""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from mecheda.mcp.server import create_mcp_server

REPO_ROOT = Path(__file__).resolve().parent.parent
CASE1_EPRJ3 = REPO_ROOT / "examples" / "case1_compact_mcu" / "project" / "compact_mcu.eprj3"


def _parse_tool_result(result: Any) -> dict[str, Any]:
    """Extract structured dict from MCPServer.call_tool return value (2.x returns CallToolResult)."""
    structured = getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        return structured
    content = getattr(result, "content", None)
    if isinstance(content, list) and content:
        text = getattr(content[0], "text", None)
        if isinstance(text, str):
            return json.loads(text)
    if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], dict):
        return result[1]
    if isinstance(result, list) and result:
        first = result[0]
        text = getattr(first, "text", None)
        if isinstance(text, str):
            return json.loads(text)
    if isinstance(result, dict):
        return result
    raise AssertionError(f"Unexpected MCP call_tool return format: {type(result)!r} -> {result!r}")


def test_mcp_server_registers_all_8_tools() -> None:
    server = create_mcp_server()
    tools = asyncio.run(server.list_tools())
    names = {t.name for t in tools}
    assert names == {
        "mecheda_doctor",
        "mecheda_extract",
        "mecheda_solve",
        "mecheda_build_cad",
        "mecheda_verify",
        "mecheda_writeback",
        "mecheda_run_case",
        "mecheda_explore_pareto",
    }


def test_mcp_server_end_to_end_pipeline_and_error_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Keep the doctor probe offline & fast (live lceda-pro is covered by error corpus / manual demo)
    monkeypatch.setattr(
        "mecheda.mcp.server.check_lceda_doctor",
        lambda: {"available": False, "error": "mocked offline"},
    )
    server = create_mcp_server()
    work_proj_dir = tmp_path / "proj"
    shutil.copytree(CASE1_EPRJ3.parent, work_proj_dir)
    proj = work_proj_dir / CASE1_EPRJ3.name

    bf = tmp_path / "bf.json"
    ss = tmp_path / "ss.json"
    cad_dir = tmp_path / "cad"
    rep = tmp_path / "rep.json"

    async def _run() -> None:
        doc = _parse_tool_result(await server.call_tool("mecheda_doctor", {}))
        assert doc["ok"] is True
        assert "build123d" in doc

        ext = _parse_tool_result(
            await server.call_tool(
                "mecheda_extract",
                {"project_path": str(proj), "out_path": str(bf)},
            )
        )
        assert ext["ok"] is True
        assert ext["components_count"] == 7

        sol = _parse_tool_result(
            await server.call_tool(
                "mecheda_solve",
                {
                    "board_features_path": str(bf),
                    "out_path": str(ss),
                    "process": "3d_print_resin",
                    "goal": "compact",
                },
            )
        )
        assert sol["ok"] is True
        assert sol["G0_wc_mm"] > 0

        cad = _parse_tool_result(
            await server.call_tool(
                "mecheda_build_cad",
                {
                    "board_features_path": str(bf),
                    "shell_spec_path": str(ss),
                    "out_dir": str(cad_dir),
                },
            )
        )
        assert cad["ok"] is True
        assert "upper_shell.stl" in cad["artifacts"]

        ver = _parse_tool_result(
            await server.call_tool(
                "mecheda_verify",
                {
                    "manifest_path": cad["manifest_path"],
                    "board_features_path": str(bf),
                    "shell_spec_path": str(ss),
                    "out_path": str(rep),
                },
            )
        )
        assert ver["ok"] is True
        assert ver["overall_status"] == "passed"
        assert ver["interference_volume_mm3"] <= 1e-6

        # Safety guard: Level 2 on routed PCB without allow_ripup -> structured ERR_ROUTED_BOARD_UNSAFE_MOVE
        wb_err = _parse_tool_result(
            await server.call_tool(
                "mecheda_writeback",
                {
                    "project_path": str(proj),
                    "shell_spec_path": str(ss),
                    "level": 2,
                    "allow_ripup": False,
                    "moves": [{"designator": "J1", "dx_mm": 1.0, "dy_mm": 0.0}],
                    "skip_cli_verify": True,
                },
            )
        )
        assert wb_err["ok"] is False
        assert wb_err["error"]["code"] == "ERR_ROUTED_BOARD_UNSAFE_MOVE"

        # Level 1 writeback succeeds
        wb_ok = _parse_tool_result(
            await server.call_tool(
                "mecheda_writeback",
                {
                    "project_path": str(proj),
                    "shell_spec_path": str(ss),
                    "level": 1,
                    "skip_cli_verify": True,
                },
            )
        )
        assert wb_ok["ok"] is True

        # 8th MCP tool: Pareto multi-process exploration
        pareto_out = tmp_path / "pareto.json"
        exp = _parse_tool_result(
            await server.call_tool(
                "mecheda_explore_pareto",
                {
                    "board_features_path": str(bf),
                    "out_path": str(pareto_out),
                },
            )
        )
        assert exp["ok"] is True
        assert exp["summary"]["total_candidates"] >= 8
        assert len(exp["pareto_front_ids"]) >= 1
        assert pareto_out.exists()

    asyncio.run(_run())
