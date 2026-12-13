"""Deterministic tolerance stackup, thermal network, and rule solver."""

from mecheda.solver.engine import solve_enclosure
from mecheda.solver.pareto import explore_pareto_candidates, render_pareto_markdown
from mecheda.solver.formulas import (
    audit_unit_consistency,
    check_snap_fit_deflection,
    check_thermal_derating,
    check_thermal_pad_compression,
    check_trace_ampacity_ipc2152,
    compute_conduction_thermal_resistance,
    compute_convection_thermal_resistance,
    compute_cutout_tolerance_stackup,
    solve_thermal_network,
)
from mecheda.solver.rules import (
    load_case_override,
    load_constraints,
    validate_against_schema,
)

__all__ = [
    "audit_unit_consistency",
    "check_snap_fit_deflection",
    "check_thermal_derating",
    "check_thermal_pad_compression",
    "check_trace_ampacity_ipc2152",
    "compute_conduction_thermal_resistance",
    "compute_convection_thermal_resistance",
    "compute_cutout_tolerance_stackup",
    "explore_pareto_candidates",
    "load_case_override",
    "load_constraints",
    "render_pareto_markdown",
    "solve_enclosure",
    "solve_thermal_network",
    "validate_against_schema",
]
