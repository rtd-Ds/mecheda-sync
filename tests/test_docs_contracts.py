"""Contract sanity checks for frozen JSON Schema and constraints_v1.json."""

from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator


REPO_ROOT = Path(__file__).resolve().parent.parent


def test_board_features_schema_is_valid_draft_2020_12() -> None:
    schema_path = REPO_ROOT / "docs" / "schemas" / "board_features.schema.json"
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
