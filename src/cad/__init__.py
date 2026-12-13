"""build123d (OpenCASCADE) parametric enclosure generator and B-rep verifier."""

from mecheda.cad.enclosure_builder import build_enclosure_cad
from mecheda.cad.svg_drawing import (
    generate_case_svg_drawings,
    render_orthographic_section_svg,
    render_tolerance_and_pareto_svg,
)
from mecheda.cad.verifier import _boolean_overlap_volume as compute_interference_volume_mm3
from mecheda.cad.verifier import verify_build_artifacts

__all__ = [
    "build_enclosure_cad",
    "compute_interference_volume_mm3",
    "generate_case_svg_drawings",
    "render_orthographic_section_svg",
    "render_tolerance_and_pareto_svg",
    "verify_build_artifacts",
]
