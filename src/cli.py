"""Offline deterministic CLI entrypoint for MechEDA-Sync."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

import build123d as bd

from mecheda import __version__
from mecheda.cad import build_enclosure_cad, verify_build_artifacts
from mecheda.eda import check_lceda_doctor, extract_board_features, writeback_project
from mecheda.errors import ErrorCode, MechEDAError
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


def _emit(payload: dict[str, Any], as_json: bool, summary: str) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, allow_nan=False))
    else:
        print(summary)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mecheda",
        description=(
            "MechEDA-Sync deterministic board-enclosure co-design CLI "
            "(extract / solve / build-cad / verify / writeback / doctor)."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command")

    p_doc = subparsers.add_parser("doctor", help="Check Python, build123d, and lceda-pro CLI readiness.")
    p_doc.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")

    p_ext = subparsers.add_parser("extract", help="Extract normalized board_features.json from .eprj3.")
    p_ext.add_argument("project", type=Path, help="Path to .eprj3 project file.")
    p_ext.add_argument("--out", type=Path, required=True, help="Output board_features.json path.")
    p_ext.add_argument("--envelope-box", action="store_true", help="Allow orthogonal envelope degradation (<=15% concave).")
    p_ext.add_argument("--override", type=Path, default=None, help="Optional case_override.yaml path.")
    p_ext.add_argument("--live-cli", action="store_true", help="Query live headless lceda-pro runtime properties, DRC, and optional 3D STEP.")
    p_ext.add_argument("--export-step", type=Path, default=None, help="With --live-cli, save exported PCBA 3D STEP to this path.")
    p_ext.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")

    p_sol = subparsers.add_parser("solve", help="Solve tolerance stackup, thermal, and process constraints.")
    p_sol.add_argument("board_features", type=Path, help="Input board_features.json path.")
    p_sol.add_argument(
        "--process",
        default="3d_print_resin",
        choices=("3d_print_resin", "3d_print_nylon", "cnc_alu", "injection_mold"),
        help="Target manufacturing process profile.",
    )
    p_sol.add_argument(
        "--goal",
        default="standard",
        choices=("standard", "compact", "thermal_coupled", "flange_mount"),
        help="Design optimization goal preset.",
    )
    p_sol.add_argument("--override", type=Path, default=None, help="Optional case_override.yaml path.")
    p_sol.add_argument("--out", type=Path, required=True, help="Output shell_spec.json path.")
    p_sol.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")

    p_cad = subparsers.add_parser("build-cad", help="Generate single-part STL/STEP shells and assembly STEP via build123d.")
    p_cad.add_argument("board_features", type=Path, help="Input board_features.json path.")
    p_cad.add_argument("shell_spec", type=Path, help="Input shell_spec.json path.")
    p_cad.add_argument("--out-dir", type=Path, required=True, help="Output directory for CAD files and run_manifest.json.")
    p_cad.add_argument("--pcba-step", type=Path, default=None, help="Optional real PCBA STEP exported by lceda-pro to align into assembly_check.step.")
    p_cad.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")

    p_ver = subparsers.add_parser("verify", help="Compute 3D boolean interference volume and verify E09 consistency.")
    p_ver.add_argument("manifest", type=Path, help="Input run_manifest.json path.")
    p_ver.add_argument("board_features", type=Path, help="Input board_features.json path.")
    p_ver.add_argument("shell_spec", type=Path, help="Input shell_spec.json path.")
    p_ver.add_argument("--out", type=Path, required=True, help="Output rule_check_report.json path.")
    p_ver.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")

    p_wb = subparsers.add_parser("writeback", help="Safely write Level 1/2 constraints back to .eprj3 with DRC.")
    p_wb.add_argument("project", type=Path, help="Path to .eprj3 project file.")
    p_wb.add_argument("shell_spec", type=Path, help="Input shell_spec.json path.")
    p_wb.add_argument("--level", type=int, default=1, choices=(1, 2), help="Writeback safety tier (1 or 2).")
    p_wb.add_argument("--allow-ripup", action="store_true", help="Authorize local fanout rip-up for Level 2 on routed PCB.")
    p_wb.add_argument("--moves", type=str, default=None, help="JSON list of Level 2 component moves: [{\"designator\":\"J1\",\"dx_mm\":2,\"dy_mm\":0}].")
    p_wb.add_argument("--skip-cli-verify", action="store_true", help="Offline disk mode (skips live lceda-pro DRC; marks status committed_unverified).")
    p_wb.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")

    p_rc = subparsers.add_parser("run-case", help="Run a full reproducible engineering case from case.yaml.")
    p_rc.add_argument("case_yaml", type=Path, help="Path to examples/<case>/case.yaml.")
    p_rc.add_argument("--out-dir", type=Path, required=True, help="Output directory for artifacts and report.md.")
    p_rc.add_argument("--evidence-dir", type=Path, default=None, help="Optional directory to mirror report.md and case_summary.json.")
    p_rc.add_argument("--skip-cli-verify", action="store_true", help="Skip live lceda-pro CLI verification during writeback.")
    p_rc.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")

    p_exp = subparsers.add_parser("explore", help="Explore multi-process Pareto frontier and deterministic veto log.")
    p_exp.add_argument("board_features", type=Path, help="Input board_features.json path.")
    p_exp.add_argument("--out", type=Path, required=True, help="Output pareto_report.json path.")
    p_exp.add_argument("--override", type=Path, default=None, help="Optional case_override.yaml path.")
    p_exp.add_argument("--markdown", type=Path, default=None, help="Optional Markdown summary report output path.")
    p_exp.add_argument("--processes", type=str, default=None, help="Comma-separated process list (default: all 4).")
    p_exp.add_argument("--goals", type=str, default=None, help="Comma-separated goal list (default: auto).")
    p_exp.add_argument("--verify-cad", action="store_true", help="Build B-rep CAD and run all 29 rules on each feasible candidate.")
    p_exp.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")

    subparsers.add_parser("mcp", help="Run the MechEDA-Sync stdio MCP Server for AI agents.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0

    as_json = bool(getattr(args, "as_json", False))

    try:
        if args.command == "doctor":
            lceda_status: dict[str, Any]
            try:
                lceda_status = check_lceda_doctor()
            except MechEDAError as exc:
                lceda_status = {"available": False, "error": exc.message}
            payload = {
                "command": "doctor",
                "version": __version__,
                "python": sys.version.split()[0],
                "build123d": getattr(bd, "__version__", "unknown"),
                "lceda_pro": lceda_status,
            }
            _emit(
                payload,
                as_json,
                f"mecheda {__version__} | Python {payload['python']} | build123d {payload['build123d']} | lceda-pro available={lceda_status['available']}",
            )
            return 0

        if args.command == "extract":
            ov = load_case_override(args.override)
            features = extract_board_features(
                args.project,
                envelope_box=args.envelope_box,
                override=ov,
                live_cli=bool(args.live_cli),
                export_step_path=args.export_step,
            )
            _write_json_atomic(args.out, features)
            payload = {
                "command": "extract",
                "status": "ok",
                "out": str(args.out),
                "geometry_mode": features["source"]["geometry_mode"],
                "extraction_modes": features["source"]["extraction_modes"],
                "step_export_path": features["source"]["step_export_path"],
                "board_bbox_mm": features["board"]["bbox_2d_mm"],
                "mounting_holes": len(features["mounting_holes"]),
                "components": len(features["components"]),
                "connectors": len(features["connectors"]),
                "warnings": len(features["extraction_warnings"]),
            }
            _emit(
                payload,
                as_json,
                f"Extracted {features['source']['project_name']} -> {args.out} "
                f"({len(features['components'])} comps, {len(features['mounting_holes'])} holes, {len(features['connectors'])} connectors).",
            )
            return 0

        if args.command == "solve":
            bf = load_json_strict(args.board_features)
            ov = load_case_override(args.override)
            spec = solve_enclosure(
                bf,
                process=args.process,
                goal=args.goal,
                override=ov,
                source_board_sha256=sha256_file(args.board_features),
            )
            _write_json_atomic(args.out, spec)
            enc = spec["enclosure"]
            ts = spec["tolerance_stackup"]
            payload = {
                "command": "solve",
                "status": "ok",
                "out": str(args.out),
                "process": spec["process"],
                "goal": spec["goal"],
                "datum_mode": spec["datum_mode"],
                "outer_dimensions_mm": [enc["outer_width_mm"], enc["outer_length_mm"], enc["outer_height_mm"]],
                "G0_wc_mm": ts["G0_wc_mm"],
                "G0_rss_mm": ts["G0_rss_mm"],
            }
            _emit(
                payload,
                as_json,
                f"Solved {spec['process']}/{spec['goal']} -> {args.out} "
                f"(outer {enc['outer_width_mm']:.2f}x{enc['outer_length_mm']:.2f}x{enc['outer_height_mm']:.2f} mm, "
                f"C01 WC={ts['G0_wc_mm']:.3f}mm / RSS={ts['G0_rss_mm']:.3f}mm).",
            )
            return 0

        if args.command == "build-cad":
            bf = load_json_strict(args.board_features)
            ss = load_json_strict(args.shell_spec)
            manifest = build_enclosure_cad(
                bf,
                ss,
                args.out_dir,
                board_features_path=args.board_features,
                shell_spec_path=args.shell_spec,
                pcba_step_path=args.pcba_step,
            )
            payload = {
                "command": "build-cad",
                "status": "ok",
                "manifest": str(args.out_dir / "run_manifest.json"),
                "artifacts": sorted(manifest["artifacts"].keys()),
            }
            _emit(
                payload,
                as_json,
                f"Built CAD artifacts in {args.out_dir}: {', '.join(payload['artifacts'])}.",
            )
            return 0

        if args.command == "verify":
            report = verify_build_artifacts(args.manifest, args.board_features, args.shell_spec)
            _write_json_atomic(args.out, report)
            ic = report["interference_check"]
            tri = report["tripartite_consistency"]
            payload = {
                "command": "verify",
                "status": "ok",
                "overall_status": report["overall_status"],
                "out": str(args.out),
                "interference_volume_mm3": ic["total_interference_volume_mm3"],
                "e09_max_diff_mm": tri["max_abs_diff_mm"],
                "summary": report["summary"],
            }
            _emit(
                payload,
                as_json,
                f"Verified -> {args.out} | status={report['overall_status']} | "
                f"C03={ic['total_interference_volume_mm3']:.6f} mm3 | E09 max_diff={tri['max_abs_diff_mm']:.4f} mm.",
            )
            return 0 if report["overall_status"] != "failed" else 1

        if args.command == "writeback":
            ss = load_json_strict(args.shell_spec)
            moves = None
            if args.moves:
                moves = json.loads(args.moves)
                if not isinstance(moves, list):
                    raise MechEDAError(
                        ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                        "--moves must be a JSON array of move objects.",
                    )
            res = writeback_project(
                args.project,
                ss,
                level=args.level,
                allow_ripup=args.allow_ripup,
                run_cli_verify=not args.skip_cli_verify,
                component_moves=moves,
            )
            payload = {"command": "writeback", **res}
            _emit(
                payload,
                as_json,
                f"Level {args.level} writeback ({res['status']}) -> {res['epcb2_path']} "
                f"(backups: {', '.join(res['backup_files'])}).",
            )
            return 0

        if args.command == "run-case":
            summary = run_engineering_case(
                args.case_yaml,
                args.out_dir,
                skip_cli_verify=args.skip_cli_verify,
                evidence_dir=args.evidence_dir,
            )
            payload = {"command": "run-case", **summary}
            _emit(
                payload,
                as_json,
                f"Case {summary['case_id']} -> {summary['overall_status']} | "
                f"C03={summary['interference_volume_mm3']:.6f} mm3 | "
                f"E09={summary['e09_max_diff_mm']:.4f} mm | report={args.out_dir / 'report.md'}",
            )
            return 0 if summary["overall_status"] != "failed" else 1

        if args.command == "explore":
            bf = load_json_strict(args.board_features)
            ov = load_case_override(args.override)
            procs = [p.strip() for p in args.processes.split(",") if p.strip()] if args.processes else None
            goals = [g.strip() for g in args.goals.split(",") if g.strip()] if args.goals else None
            pareto_rep = explore_pareto_candidates(
                bf,
                override=ov,
                processes=procs,
                goals=goals,
                source_board_sha256=sha256_file(args.board_features),
                verify_cad=bool(args.verify_cad),
            )
            _write_json_atomic(args.out, pareto_rep)
            if args.markdown is not None:
                args.markdown.parent.mkdir(parents=True, exist_ok=True)
                args.markdown.write_text(render_pareto_markdown(pareto_rep), encoding="utf-8")
            s = pareto_rep["summary"]
            payload = {
                "command": "explore",
                "status": "ok",
                "out": str(args.out),
                "markdown": str(args.markdown) if args.markdown else None,
                "summary": s,
                "pareto_front_ids": pareto_rep["pareto_front_ids"],
                "recommended_candidate_id": pareto_rep["recommended_candidate_id"],
            }
            _emit(
                payload,
                as_json,
                f"Explored {s['total_candidates']} candidates -> feasible={s['feasible_count']}, "
                f"vetoed={s['vetoed_count']}, pareto_front={pareto_rep['pareto_front_ids']}, "
                f"recommended={pareto_rep['recommended_candidate_id']}.",
            )
            return 0

        if args.command == "mcp":
            from mecheda.mcp.server import main as mcp_main

            return mcp_main()

        return 0
    except MechEDAError as exc:
        if as_json:
            print(json.dumps(exc.to_dict(), ensure_ascii=False), file=sys.stderr)
        else:
            print(f"{exc}\nRemediation: {exc.remediation}", file=sys.stderr)
        return exc.exit_code
    except (json.JSONDecodeError, KeyError, TypeError, ValueError, OSError) as exc:
        wrapped = MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Unexpected input or runtime error ({type(exc).__name__}): {exc}",
            details={"exception_type": type(exc).__name__},
        )
        if as_json:
            print(json.dumps(wrapped.to_dict(), ensure_ascii=False), file=sys.stderr)
        else:
            print(f"{wrapped}\nRemediation: {wrapped.remediation}", file=sys.stderr)
        return wrapped.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
