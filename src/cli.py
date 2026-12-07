"""Offline deterministic CLI entrypoint for MechEDA-Sync."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from mecheda import __version__
from mecheda.errors import MechEDAError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mecheda",
        description=(
            "MechEDA-Sync deterministic board-enclosure co-design CLI "
            "(extract / solve / build-cad / verify / writeback)."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command")

    for name, help_text in (
        ("extract", "Extract normalized board_features.json from .eprj3."),
        ("solve", "Solve tolerance stackup, thermal, and process constraints."),
        ("build-cad", "Generate single-part STL shells and assembly STEP via build123d."),
        ("verify", "Compute 3D boolean interference volume and verify E09 consistency."),
        ("writeback", "Safely write Level 1/2 constraints back to .eprj3 with DRC."),
        ("doctor", "Check Python, build123d, and lceda-pro CLI readiness."),
    ):
        sub = subparsers.add_parser(name, help=help_text)
        sub.add_argument(
            "--json",
            action="store_true",
            dest="as_json",
            help="Emit machine-readable JSON output.",
        )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0

    try:
        payload = {
            "command": args.command,
            "version": __version__,
            "status": "not_implemented_yet",
            "message": f"Subcommand '{args.command}' scaffold is ready; vertical slice lands in P6.",
        }
        if getattr(args, "as_json", False):
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print(payload["message"])
        return 0
    except MechEDAError as exc:
        if getattr(args, "as_json", False):
            print(json.dumps(exc.to_dict(), ensure_ascii=False), file=sys.stderr)
        else:
            print(f"{exc}\nRemediation: {exc.remediation}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
