"""Unit tests for canonical error/warning codes and CLI scaffold."""

from __future__ import annotations

import json

import pytest

from mecheda import (
    DiagnosticWarning,
    ERROR_CATALOG,
    ErrorCode,
    MechEDAError,
    WARNING_CATALOG,
    WarningCode,
    __version__,
)
from mecheda.cli import main


def test_error_catalog_covers_all_codes() -> None:
    expected = {
        "ERR_INVALID_OR_MISSING_OUTLINE",
        "ERR_UNSUPPORTED_BOARD_GEOMETRY",
        "ERR_ROUTED_BOARD_UNSAFE_MOVE",
        "ERR_PROCESS_CONSTRAINT_BLOCKER",
        "ERR_LCEDA_CLI_UNAVAILABLE",
        "ERR_SCHEMA_VALIDATION_FAILED",
        "ERR_NO_FEASIBLE_SOLUTION",
        "ERR_CAD_EXPORT_FAILED",
    }
    assert {code.value for code in ErrorCode} == expected
    assert set(ERROR_CATALOG.keys()) == set(ErrorCode)
    exit_codes = [meta["exit_code"] for meta in ERROR_CATALOG.values()]
    assert len(exit_codes) == len(set(exit_codes))
    assert all(isinstance(meta["retryable"], bool) for meta in ERROR_CATALOG.values())


def test_warning_catalog_covers_all_codes() -> None:
    expected = {
        "WARN_HEIGHT_FALLBACK_ESTIMATED",
        "WARN_AMBIGUOUS_CONNECTOR",
    }
    assert {code.value for code in WarningCode} == expected
    assert set(WARNING_CATALOG.keys()) == set(WarningCode)


def test_mecheda_error_serialization() -> None:
    err = MechEDAError(
        ErrorCode.ERR_ROUTED_BOARD_UNSAFE_MOVE,
        "Cannot shift J1 on routed board without rip-up.",
        details={"designator": "J1", "is_routed": True},
    )
    data = err.to_dict()
    assert data["code"] == "ERR_ROUTED_BOARD_UNSAFE_MOVE"
    assert data["severity"] == "error"
    assert data["exit_code"] == 12
    assert data["retryable"] is False
    assert data["details"]["designator"] == "J1"
    assert "--allow-ripup" in data["remediation"]


def test_infrastructure_error_serialization() -> None:
    err = MechEDAError(
        ErrorCode.ERR_NO_FEASIBLE_SOLUTION,
        "Compact -20% conflicts with A02 min wall thickness.",
        details={"conflicting_rule_ids": ["A02", "C04"]},
    )
    data = err.to_dict()
    assert data["code"] == "ERR_NO_FEASIBLE_SOLUTION"
    assert data["exit_code"] == 16
    assert data["retryable"] is False
    assert data["details"]["conflicting_rule_ids"] == ["A02", "C04"]


def test_diagnostic_warning_serialization() -> None:
    warn = DiagnosticWarning(
        code=WarningCode.WARN_AMBIGUOUS_CONNECTOR,
        message="Header H1 is > 3.0 mm from all board edges.",
        details={"designator": "H1", "min_edge_distance_mm": 8.5},
    )
    data = warn.to_dict()
    assert data["code"] == "WARN_AMBIGUOUS_CONNECTOR"
    assert data["severity"] == "warning"
    assert "case_override.yaml" in data["suggestion"]


def test_cli_json_scaffold(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["doctor", "--json"])
    assert rc == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["command"] == "doctor"
    assert payload["version"] == __version__
