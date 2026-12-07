"""Constraint dictionary, schema validator, and case_override.yaml loader."""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from mecheda.errors import ErrorCode, MechEDAError

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CONSTRAINTS_PATH = REPO_ROOT / "docs" / "constraints_v1.json"
SCHEMAS_DIR = REPO_ROOT / "docs" / "schemas"

OVERRIDE_ALLOWED_TOP_KEYS = {
    "schema_version",
    "datum_mode",
    "thermal",
    "connectors",
}
OVERRIDE_ALLOWED_THERMAL_KEYS = {
    "ambient_temp_c",
    "max_junction_temp_c",
    "tim_conductivity_w_mk",
    "tim_free_thickness_mm",
    "power_sources",
}
OVERRIDE_ALLOWED_POWER_SOURCE_KEYS = {
    "designator",
    "power_w",
    "r_jc_k_w",
    "t_j_max_c",
    "t_op_max_c",
    "package_top_area_mm2",
}
OVERRIDE_ALLOWED_CONNECTOR_KEYS = {
    "designator",
    "action",
    "access_face",
}
VALID_ACCESS_FACES = {"north", "south", "east", "west", "top", "bottom"}
VALID_DATUM_MODES = {"screw_clearance_hole", "locating_pin", "board_edge_slot"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_json(data: Any) -> str:
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@lru_cache(maxsize=1)
def load_constraints() -> dict[str, Any]:
    return json.loads(CONSTRAINTS_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=8)
def load_schema(schema_name: str) -> dict[str, Any]:
    path = SCHEMAS_DIR / schema_name
    if not path.exists():
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Schema file not found: {schema_name}",
            details={"schema_name": schema_name},
        )
    return json.loads(path.read_text(encoding="utf-8"))


def validate_against_schema(data: dict[str, Any], schema_name: str) -> None:
    schema = load_schema(schema_name)
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
    if errors:
        first = errors[0]
        field_path = ".".join(str(p) for p in first.path) or "<root>"
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Validation failed against {schema_name} at '{field_path}': {first.message}",
            details={
                "schema_name": schema_name,
                "field_path": field_path,
                "error_count": len(errors),
                "first_error": first.message,
            },
        )


def load_case_override(path: Path | None) -> dict[str, Any]:
    """Load and strictly whitelist-validate case_override.yaml per SKILL.md."""
    if path is None:
        return {}
    if not path.exists():
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Override file not found: {path}",
            details={"path": str(path)},
        )
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Invalid YAML syntax in override file: {exc}",
            details={"path": str(path)},
        ) from exc

    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            "case_override.yaml root must be a mapping.",
            details={"path": str(path)},
        )
    return validate_case_override_dict(raw)


def validate_case_override_dict(raw: dict[str, Any]) -> dict[str, Any]:
    unknown_top = sorted(set(raw.keys()) - OVERRIDE_ALLOWED_TOP_KEYS)
    if unknown_top:
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Unknown top-level key(s) in case_override.yaml: {unknown_top}",
            details={"unknown_keys": unknown_top},
        )
    if "schema_version" in raw and str(raw["schema_version"]) != "1.0":
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Unsupported case_override.yaml schema_version: {raw['schema_version']!r} (expected '1.0').",
            details={"schema_version": raw["schema_version"]},
        )
    if "datum_mode" in raw and raw["datum_mode"] not in VALID_DATUM_MODES:
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Invalid datum_mode in case_override.yaml: {raw['datum_mode']!r}",
            details={"datum_mode": raw["datum_mode"], "allowed": sorted(VALID_DATUM_MODES)},
        )
    if "thermal" in raw:
        thermal = raw["thermal"]
        if not isinstance(thermal, dict):
            raise MechEDAError(
                ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                "case_override.yaml 'thermal' must be a mapping.",
            )
        unknown_th = sorted(set(thermal.keys()) - OVERRIDE_ALLOWED_THERMAL_KEYS)
        if unknown_th:
            raise MechEDAError(
                ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                f"Unknown key(s) in case_override.yaml thermal section: {unknown_th}",
                details={"unknown_keys": unknown_th},
            )
        if "power_sources" in thermal:
            if not isinstance(thermal["power_sources"], list):
                raise MechEDAError(
                    ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                    "case_override.yaml thermal.power_sources must be a list.",
                )
            for idx, item in enumerate(thermal["power_sources"]):
                if not isinstance(item, dict):
                    raise MechEDAError(
                        ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                        f"thermal.power_sources[{idx}] must be a mapping.",
                    )
                unknown_ps = sorted(set(item.keys()) - OVERRIDE_ALLOWED_POWER_SOURCE_KEYS)
                if unknown_ps:
                    raise MechEDAError(
                        ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                        f"Unknown key(s) in thermal.power_sources[{idx}]: {unknown_ps}",
                        details={"unknown_keys": unknown_ps},
                    )
    if "connectors" in raw:
        conns = raw["connectors"]
        if not isinstance(conns, list):
            raise MechEDAError(
                ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                "case_override.yaml 'connectors' must be a list.",
            )
        for idx, item in enumerate(conns):
            if not isinstance(item, dict):
                raise MechEDAError(
                    ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                    f"connectors[{idx}] must be a mapping.",
                )
            unknown_c = sorted(set(item.keys()) - OVERRIDE_ALLOWED_CONNECTOR_KEYS)
            if unknown_c:
                raise MechEDAError(
                    ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                    f"Unknown key(s) in connectors[{idx}]: {unknown_c}",
                    details={"unknown_keys": unknown_c},
                )
            action = item.get("action")
            if action not in {"cutout", "ignore"}:
                raise MechEDAError(
                    ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                    f"connectors[{idx}].action must be 'cutout' or 'ignore', got {action!r}.",
                )
            if action == "cutout" and item.get("access_face") not in VALID_ACCESS_FACES:
                raise MechEDAError(
                    ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                    f"connectors[{idx}].access_face must be one of {sorted(VALID_ACCESS_FACES)}.",
                )
    return dict(raw)
