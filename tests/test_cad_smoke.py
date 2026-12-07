"""Smoke tests for build123d STEP/STL export and exact 3D boolean interference."""

from __future__ import annotations

from pathlib import Path

from build123d import Box, Compound, Pos, export_step, export_stl, import_step

from mecheda.cad import compute_interference_volume_mm3


def test_boolean_interference_overlap_and_clear() -> None:
    box_a = Box(10.0, 10.0, 10.0)
    box_b_overlap = Pos(5.0, 0.0, 0.0) * Box(10.0, 10.0, 10.0)
    box_c_clear = Pos(10.5, 0.0, 0.0) * Box(10.0, 10.0, 10.0)

    overlap_vol = compute_interference_volume_mm3(box_a, box_b_overlap)
    clear_vol = compute_interference_volume_mm3(box_a, box_c_clear)

    assert abs(overlap_vol - 500.0) < 1e-6
    assert abs(clear_vol - 0.0) < 1e-6


def test_step_roundtrip_and_single_part_stl_export(tmp_path: Path) -> None:
    part_lower = Box(40.0, 30.0, 5.0)
    part_upper = Pos(0.0, 0.0, 10.0) * Box(40.0, 30.0, 5.0)
    assembly = Compound(label="assembly_check", children=[part_lower, part_upper])

    step_file = tmp_path / "assembly_check.step"
    stl_file = tmp_path / "lower_shell.stl"

    export_step(assembly, str(step_file))
    export_stl(part_lower, str(stl_file))

    assert step_file.exists() and step_file.stat().st_size > 0
    assert stl_file.exists() and stl_file.stat().st_size > 0

    reimported = import_step(str(step_file))
    expected_total_vol = 2.0 * (40.0 * 30.0 * 5.0)
    assert abs(float(reimported.volume) - expected_total_vol) < 1e-3
