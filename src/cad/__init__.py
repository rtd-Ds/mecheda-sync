"""build123d (OpenCASCADE) parametric enclosure generator and B-rep verifier."""

from mecheda.cad.enclosure_builder import build_enclosure_cad
from mecheda.cad.verifier import _boolean_overlap_volume as compute_interference_volume_mm3
from mecheda.cad.verifier import verify_build_artifacts

__all__ = [
    "build_enclosure_cad",
    "compute_interference_volume_mm3",
    "verify_build_artifacts",
]
