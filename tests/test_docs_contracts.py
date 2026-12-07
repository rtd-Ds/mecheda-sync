"""Contract sanity checks for frozen JSON Schema and constraints_v1.json."""

from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator


REPO_ROOT = Path(__file__).resolve().parent.parent


def test_frozen_schemas_are_valid_draft_2020_12() -> None:
    for name in (
        "board_features.schema.json",
        "shell_spec.schema.json",
        "rule_check_report.schema.json",
    ):
        schema_path = REPO_ROOT / "docs" / "schemas" / name
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)


def test_constraints_v1_has_29_unique_rules_and_4_processes() -> None:
    constraints_path = REPO_ROOT / "docs" / "constraints_v1.json"
    data = json.loads(constraints_path.read_text(encoding="utf-8"))

    expected_processes = {
        "3d_print_resin",
        "3d_print_nylon",
        "cnc_alu",
        "injection_mold",
    }
    assert set(data["process_profiles"].keys()) == expected_processes

    rule_ids = [rule["rule_id"] for rule in data["rules"]]
    assert len(rule_ids) == 29
    assert len(set(rule_ids)) == 29

    rules_by_id = {rule["rule_id"]: rule for rule in data["rules"]}
    assert rules_by_id["C03"]["thresholds"]["numerical_noise_eps_mm3"] == 1e-6
    assert rules_by_id["E09"]["thresholds"]["dimension_sync_tol_mm"] == 0.01
    assert rules_by_id["A19"]["severity_by_process"]["3d_print_resin"] == "blocker"

    schema_path = REPO_ROOT / "docs" / "schemas" / "board_features.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    warn_severities = schema["properties"]["extraction_warnings"]["items"]["properties"]["severity"]["enum"]
    assert "error" not in warn_severities
    assert "geometry_mode" in schema["properties"]["source"]["properties"]
