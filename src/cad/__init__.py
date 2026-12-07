"""Parametric CAD layer powered by build123d (OpenCASCADE).

Exports single-part STL files (upper_shell.stl / lower_shell.stl), centered
assembly_check.step for SolidWorks verification, and exact 3D boolean
interference volumes.
"""

from __future__ import annotations

from build123d import Shape


def compute_interference_volume_mm3(shape_a: Shape, shape_b: Shape) -> float:
    """Return the exact 3D boolean intersection volume (in mm^3) of two shapes."""
    intersection = shape_a & shape_b
    return float(intersection.volume)


__all__ = ["compute_interference_volume_mm3"]
