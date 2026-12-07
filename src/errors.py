"""Standard error and warning codes for MechEDA-Sync.

Single source of truth: docs/01_interfaces_and_rules.md & SKILL.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ErrorCode(str, Enum):
    """Blocking error codes shared across CLI, MCP Server, and test suites."""

    # Domain & EDA/CAD boundary errors (10-14)
    ERR_INVALID_OR_MISSING_OUTLINE = "ERR_INVALID_OR_MISSING_OUTLINE"
    ERR_UNSUPPORTED_BOARD_GEOMETRY = "ERR_UNSUPPORTED_BOARD_GEOMETRY"
    ERR_ROUTED_BOARD_UNSAFE_MOVE = "ERR_ROUTED_BOARD_UNSAFE_MOVE"
    ERR_PROCESS_CONSTRAINT_BLOCKER = "ERR_PROCESS_CONSTRAINT_BLOCKER"
    ERR_LCEDA_CLI_UNAVAILABLE = "ERR_LCEDA_CLI_UNAVAILABLE"

    # General pipeline & solver infrastructure errors (15-17)
    ERR_SCHEMA_VALIDATION_FAILED = "ERR_SCHEMA_VALIDATION_FAILED"
    ERR_NO_FEASIBLE_SOLUTION = "ERR_NO_FEASIBLE_SOLUTION"
    ERR_CAD_EXPORT_FAILED = "ERR_CAD_EXPORT_FAILED"


class WarningCode(str, Enum):
    """Non-blocking degradation / ambiguity warnings."""

    WARN_HEIGHT_FALLBACK_ESTIMATED = "WARN_HEIGHT_FALLBACK_ESTIMATED"
    WARN_AMBIGUOUS_CONNECTOR = "WARN_AMBIGUOUS_CONNECTOR"


ERROR_CATALOG: dict[ErrorCode, dict[str, Any]] = {
    ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE: {
        "exit_code": 10,
        "retryable": False,
        "summary": "Missing closed board outline or invalid .eprj3 structure.",
        "default_remediation": (
            "Verify closed BoardOutline (layer 11) in EasyEDA Pro and run "
            "'lceda-pro format validate' before retrying."
        ),
    },
    ErrorCode.ERR_UNSUPPORTED_BOARD_GEOMETRY: {
        "exit_code": 11,
        "retryable": False,
        "summary": (
            "Board geometry is outside orthogonal rigid single-board scope "
            "(e.g. FPC, multi-board, angled side connector, or non-orthogonal concave outline)."
        ),
        "default_remediation": (
            "For rigid single boards with minor cutouts and no angled side ports, "
            "retry 'mecheda extract --envelope-box' (uses screw-boss datum; disables edge slot)."
        ),
    },
    ErrorCode.ERR_ROUTED_BOARD_UNSAFE_MOVE: {
        "exit_code": 12,
        "retryable": False,
        "summary": "Refused Level 2 component move on a routed PCB without rip-up.",
        "default_remediation": (
            "Use 'mecheda writeback --level 1' (outline/holes/keepout/vias only) or pass "
            "'--allow-ripup' to explicitly authorize local fanout rip-up."
        ),
    },
    ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER: {
        "exit_code": 13,
        "retryable": False,
        "summary": "Triggered a blocker-level manufacturing process constraint.",
        "default_remediation": (
            "Adjust shell parameters to satisfy process profile limits (e.g. switch "
            "resin snap-fit to screw bosses for A19, thicken wall for A01/A02, or "
            "export single-solid STL files for A17)."
        ),
    },
    ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE: {
        "exit_code": 14,
        "retryable": True,
        "summary": "lceda-pro CLI is unavailable, timed out, or exited unexpectedly.",
        "default_remediation": (
            "Run 'lceda-pro doctor' and ensure EasyEDA Pro CLI is installed and "
            "accessible outside restricted sandboxes."
        ),
    },
    ErrorCode.ERR_SCHEMA_VALIDATION_FAILED: {
        "exit_code": 15,
        "retryable": False,
        "summary": (
            "Input JSON/YAML failed schema validation, has unsupported schema_version, "
            "or contains unknown keys in case_override.yaml."
        ),
        "default_remediation": (
            "Check the offending field path in 'details' against the frozen JSON Schema "
            "or SKILL.md case_override.yaml specification."
        ),
    },
    ErrorCode.ERR_NO_FEASIBLE_SOLUTION: {
        "exit_code": 16,
        "retryable": False,
        "summary": (
            "Hard manufacturing, clearance, or thermal constraints have an empty feasible "
            "set for the requested goal preset (e.g. compact -20% conflicts with A01/C04)."
        ),
        "default_remediation": (
            "Inspect conflicting rule_ids in 'details' and relax the goal preset "
            "(e.g. switch from 'compact' to 'standard' or change process profile)."
        ),
    },
    ErrorCode.ERR_CAD_EXPORT_FAILED: {
        "exit_code": 17,
        "retryable": True,
        "summary": (
            "OpenCASCADE/build123d geometry build, non-manifold/watertight check, or "
            "STEP/STL disk export failed."
        ),
        "default_remediation": (
            "Inspect geometry diagnostics in 'details' (e.g. fillet/offset self-intersection, "
            "multi-solid STL violation, or disk permission) and retry after adjusting parameters."
        ),
    },
}

WARNING_CATALOG: dict[WarningCode, dict[str, str]] = {
    WarningCode.WARN_HEIGHT_FALLBACK_ESTIMATED: {
        "summary": "Component 3D STEP missing; fell back to estimated height.",
        "default_suggestion": (
            "Reserve at least C04 >= 0.80 mm Z clearance, mark tightly coupled checks as "
            "'undetermined', and report overall_status='passed_with_warnings' until STEP models exist."
        ),
    },
    WarningCode.WARN_AMBIGUOUS_CONNECTOR: {
        "summary": "Connector is deep inside the board (> 3.0 mm from edges) or equidistant to two edges.",
        "default_suggestion": (
            "Side wall cutout skipped by default; specify 'access_face' or 'ignore: true' "
            "explicitly in 'case_override.yaml'."
        ),
    },
}


@dataclass(frozen=True)
class DiagnosticWarning:
    """Structured non-blocking warning attached to extraction or solver reports."""

    code: WarningCode
    message: str
    details: dict[str, Any] = field(default_factory=dict)
    suggestion: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code.value,
            "severity": "warning",
            "message": self.message,
            "details": dict(self.details),
            "suggestion": (
                self.suggestion
                if self.suggestion is not None
                else WARNING_CATALOG[self.code]["default_suggestion"]
            ),
        }


class MechEDAError(Exception):
    """Structured domain exception carrying a canonical ErrorCode."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        remediation: str | None = None,
    ) -> None:
        super().__init__(f"[{code.value}] {message}")
        meta = ERROR_CATALOG[code]
        self.code = code
        self.message = message
        self.details: dict[str, Any] = dict(details) if details else {}
        self.remediation: str = remediation or str(meta["default_remediation"])
        self.exit_code: int = int(meta["exit_code"])
        self.retryable: bool = bool(meta["retryable"])

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code.value,
            "severity": "error",
            "message": self.message,
            "details": dict(self.details),
            "remediation": self.remediation,
            "exit_code": self.exit_code,
            "retryable": self.retryable,
        }
