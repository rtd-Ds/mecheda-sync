"""Standard MCP Server exposing MechEDA-Sync deterministic tools (MCP Python SDK 2.x)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import build123d as bd
from mcp.server.mcpserver import MCPServer

from mecheda import __version__
from mecheda.cad import build_enclosure_cad, verify_build_artifacts
from mecheda.eda import check_lceda_doctor, extract_board_features, writeback_project
from mecheda.errors import MechEDAError
from mecheda.runner import run_engineering_case
from mecheda.solver import (
    explore_pareto_candidates,
    load_case_override,
    render_pareto_markdown,
    solve_enclosure,
)
from mecheda.solver.rules import load_json_strict, sha256_file


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def _err_payload(exc: MechEDAError) -> dict[str, Any]:
    return {"ok": False, "error": exc.to_dict()}


def create_mcp_server() -> MCPServer:
    """Create and configure the MechEDA-Sync MCPServer instance."""
    server = MCPServer(
        name="mecheda-sync",
        version=__version__,
        instructions=(
            "Deterministic PCB-enclosure electro-mechanical-thermal co-design tools for "
            "EasyEDA Pro (.eprj3) and build123d. Never perform mental arithmetic for tolerances, "
            "thermal resistance, or interference volume; always invoke these tools and cite rule_ids. "
            "Coexists with official 'lceda-pro --mcp' (which handles schematic/PCB authoring)."
        ),
    )

    @server.tool(
        name="mecheda_doctor",
        description="Check Python, build123d/OCP, and lceda-pro CLI availability and versions.",
    )
    def mecheda_doctor() -> dict[str, Any]:
        try:
            lceda_status = check_lceda_doctor()
        except MechEDAError as exc:
            lceda_status = {"available": False, "error": exc.message, "code": exc.code.value}
        return {
            "ok": True,
            "version": __version__,
            "python": sys.version.split()[0],
            "build123d": getattr(bd, "__version__", "unknown"),
            "lceda_pro": lceda_status,
        }

    @server.tool(
        name="mecheda_extract",
        description="Extract normalized board_features.json from an EasyEDA Pro .eprj3 project.",
    )
    def mecheda_extract(
        project_path: str,
        out_path: str,
        envelope_box: bool = False,
        override_path: str | None = None,
        live_cli: bool = False,
        export_step_path: str | None = None,
    ) -> dict[str, Any]:
        try:
            ov = load_case_override(Path(override_path)) if override_path else None
            features = extract_board_features(
                Path(project_path),
                envelope_box=envelope_box,
                override=ov,
                live_cli=live_cli,
                export_step_path=Path(export_step_path) if export_step_path else None,
            )
            out = Path(out_path)
            _write_json_atomic(out, features)
            return {
                "ok": True,
                "out_path": str(out),
                "project_name": features["source"]["project_name"],
                "geometry_mode": features["source"]["geometry_mode"],
                "extraction_modes": features["source"]["extraction_modes"],
                "step_export_path": features["source"]["step_export_path"],
                "board_bbox_mm": features["board"]["bbox_2d_mm"],
                "components_count": len(features["components"]),
                "mounting_holes_count": len(features["mounting_holes"]),
                "connectors_count": len(features["connectors"]),
                "warnings": features["extraction_warnings"],
            }
        except MechEDAError as exc:
            return _err_payload(exc)

    @server.tool(
        name="mecheda_solve",
        description=(
            "Deterministically solve tolerance stackup (C01 WC/RSS), thermal network (D01-D03/E02), "
            "and process rules to emit shell_spec.json."
        ),
    )
    def mecheda_solve(
        board_features_path: str,
        out_path: str,
        process: str = "3d_print_resin",
        goal: str = "standard",
        override_path: str | None = None,
    ) -> dict[str, Any]:
        try:
            bf_p = Path(board_features_path)
            bf = load_json_strict(bf_p)
            ov = load_case_override(Path(override_path)) if override_path else None
            spec = solve_enclosure(
                bf,
                process=process,
                goal=goal,
                override=ov,
                source_board_sha256=sha256_file(bf_p),
            )
            out = Path(out_path)
            _write_json_atomic(out, spec)
            enc = spec["enclosure"]
            ts = spec["tolerance_stackup"]
            return {
                "ok": True,
                "out_path": str(out),
                "process": spec["process"],
                "goal": spec["goal"],
                "datum_mode": spec["datum_mode"],
                "outer_dimensions_mm": [
                    enc["outer_width_mm"],
                    enc["outer_length_mm"],
                    enc["outer_height_mm"],
                ],
                "outer_volume_mm3": enc["outer_volume_mm3"],
                "G0_wc_mm": ts["G0_wc_mm"],
                "G0_rss_mm": ts["G0_rss_mm"],
                "warnings": spec["solver_warnings"],
            }
        except MechEDAError as exc:
            return _err_payload(exc)

    @server.tool(
        name="mecheda_build_cad",
        description=(
            "Generate single-part STL/STEP shells and assembly_check.step via build123d "
            "with run_manifest.json SHA-256 lineage."
        ),
    )
    def mecheda_build_cad(
        board_features_path: str,
        shell_spec_path: str,
        out_dir: str,
        pcba_step_path: str | None = None,
    ) -> dict[str, Any]:
        try:
            bf_p = Path(board_features_path)
            ss_p = Path(shell_spec_path)
            out_d = Path(out_dir)
            manifest = build_enclosure_cad(
                load_json_strict(bf_p),
                load_json_strict(ss_p),
                out_d,
                board_features_path=bf_p,
                shell_spec_path=ss_p,
                pcba_step_path=Path(pcba_step_path) if pcba_step_path else None,
            )
            return {
                "ok": True,
                "manifest_path": str(out_d / "run_manifest.json"),
                "artifacts": sorted(manifest["artifacts"].keys()),
                "process": manifest["process"],
            }
        except MechEDAError as exc:
            return _err_payload(exc)

    @server.tool(
        name="mecheda_verify",
        description=(
            "Verify 3D B-rep boolean interference (C03 <= 1e-6 mm^3), STL 2-manifold topology (A17), "
            "tripartite consistency (E09 <= 0.01 mm), and all 29 deterministic rules."
        ),
    )
    def mecheda_verify(
        manifest_path: str,
        board_features_path: str,
        shell_spec_path: str,
        out_path: str,
    ) -> dict[str, Any]:
        try:
            report = verify_build_artifacts(
                Path(manifest_path),
                Path(board_features_path),
                Path(shell_spec_path),
            )
            out = Path(out_path)
            _write_json_atomic(out, report)
            ic = report["interference_check"]
            tri = report["tripartite_consistency"]
            return {
                "ok": True,
                "out_path": str(out),
                "overall_status": report["overall_status"],
                "interference_volume_mm3": ic["total_interference_volume_mm3"],
                "e09_max_diff_mm": tri["max_abs_diff_mm"],
                "summary": report["summary"],
            }
        except MechEDAError as exc:
            return _err_payload(exc)

    @server.tool(
        name="mecheda_writeback",
        description=(
            "Safely write Level 1 (keepout/height rules) or authorized Level 2 (component moves) "
            "back into .eprj3 with non-destructive .bak backups. Defaults to Level 1."
        ),
    )
    def mecheda_writeback(
        project_path: str,
        shell_spec_path: str,
        level: int = 1,
        allow_ripup: bool = False,
        moves: list[dict[str, Any]] | None = None,
        skip_cli_verify: bool = False,
    ) -> dict[str, Any]:
        try:
            ss = load_json_strict(Path(shell_spec_path))
            res = writeback_project(
                Path(project_path),
                ss,
                level=level,
                allow_ripup=allow_ripup,
                run_cli_verify=not skip_cli_verify,
                component_moves=moves,
            )
            return {"ok": True, **res}
        except MechEDAError as exc:
            return _err_payload(exc)

    @server.tool(
        name="mecheda_run_case",
        description="Execute a full reproducible case.yaml pipeline and emit report.md + case_summary.json.",
    )
    def mecheda_run_case(
        case_yaml_path: str,
        out_dir: str,
        skip_cli_verify: bool = True,
    ) -> dict[str, Any]:
        try:
            summary = run_engineering_case(
                Path(case_yaml_path),
                Path(out_dir),
                skip_cli_verify=skip_cli_verify,
            )
            return {"ok": True, "report_path": str(Path(out_dir) / "report.md"), **summary}
        except MechEDAError as exc:
            return _err_payload(exc)

    @server.tool(
        name="mecheda_explore_pareto",
        description=(
            "Explore all 4 manufacturing processes x design goals deterministically, returning "
            "a 4D Pareto non-dominated frontier [volume, max_T_j, G0, cost_index] and structured veto_log."
        ),
    )
    def mecheda_explore_pareto(
        board_features_path: str,
        out_path: str,
        override_path: str | None = None,
        markdown_path: str | None = None,
        processes: list[str] | None = None,
        goals: list[str] | None = None,
        verify_cad: bool = False,
    ) -> dict[str, Any]:
        try:
            bf_p = Path(board_features_path)
            bf = load_json_strict(bf_p)
            ov = load_case_override(Path(override_path)) if override_path else None
            pareto_rep = explore_pareto_candidates(
                bf,
                override=ov,
                processes=processes,
                goals=goals,
                source_board_sha256=sha256_file(bf_p),
                verify_cad=verify_cad,
            )
            out = Path(out_path)
            _write_json_atomic(out, pareto_rep)
            if markdown_path:
                md_p = Path(markdown_path)
                md_p.parent.mkdir(parents=True, exist_ok=True)
                md_p.write_text(render_pareto_markdown(pareto_rep), encoding="utf-8")
            return {
                "ok": True,
                "out_path": str(out),
                "markdown_path": markdown_path,
                "evaluation_stage": pareto_rep["evaluation_stage"],
                "summary": pareto_rep["summary"],
                "pareto_front_ids": pareto_rep["pareto_front_ids"],
                "recommended_candidate_id": pareto_rep["recommended_candidate_id"],
                "veto_log": pareto_rep["veto_log"],
            }
        except MechEDAError as exc:
            return _err_payload(exc)

    return server


def main() -> int:
    server = create_mcp_server()
    server.run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
