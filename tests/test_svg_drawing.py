"""P9.4 tests: deterministic SVG engineering drawings & Pareto/tolerance charts."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from mecheda.runner import run_engineering_case

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_p94_case2_generates_valid_orthographic_thermal_pedestal_and_pareto_svgs(tmp_path: Path) -> None:
    out_dir = tmp_path / "case2_svg"
    ev_dir = tmp_path / "ev_case2"
    summary = run_engineering_case(
        REPO_ROOT / "examples" / "case2_power_thermal" / "case.yaml",
        out_dir,
        skip_cli_verify=True,
        evidence_dir=ev_dir,
    )
    assert summary["svg_drawings"] == [
        "enclosure_orthographic_section.svg",
        "tolerance_and_pareto.svg",
    ]

    for base in (out_dir, ev_dir):
        ortho_p = base / "assets" / "enclosure_orthographic_section.svg"
        pareto_p = base / "assets" / "tolerance_and_pareto.svg"
        assert ortho_p.exists()
        assert pareto_p.exists()

        ortho_txt = ortho_p.read_text(encoding="utf-8")
        pareto_txt = pareto_p.read_text(encoding="utf-8")

        # Strict XML well-formedness check
        root_o = ET.fromstring(ortho_txt)
        root_p = ET.fromstring(pareto_txt)
        assert root_o.tag.endswith("svg")
        assert root_p.tag.endswith("svg")

        # Key engineering features present in Case 2 section drawing
        assert "Section A-A" in ortho_txt
        assert "导热凸台" in ortho_txt
        assert "蓝色导热垫 TIM" in ortho_txt
        assert "阶梯止口" in ortho_txt
        assert "螺丝柱" in ortho_txt
        assert "93.90" in ortho_txt

        # Key tolerance & Pareto elements present in chart SVG
        assert "Worst-Case" in pareto_txt
        assert "RSS" in pareto_txt
        assert "D01" in pareto_txt
        assert "cnc_alu" in pareto_txt
        assert "★ cnc_alu/thm" in pareto_txt
        # Zero-length degenerate polyline must not appear when only 1 feasible 2D point exists
        assert "<polyline" not in pareto_txt

        rep_txt = (base / "report.md").read_text(encoding="utf-8")
        assert "./assets/enclosure_orthographic_section.svg" in rep_txt
        assert "./assets/tolerance_and_pareto.svg" in rep_txt
        assert "cnc_alu__thermal_coupled" in rep_txt


def test_p94_case1_and_case3_svg_drawings_are_valid_xml(tmp_path: Path) -> None:
    import json

    for case_dir in ("case1_compact_mcu", "case3_can_flange"):
        out_dir = tmp_path / case_dir
        summary = run_engineering_case(
            REPO_ROOT / "examples" / case_dir / "case.yaml",
            out_dir,
            skip_cli_verify=True,
        )
        assert len(summary["svg_drawings"]) == 2
        for fname in summary["svg_drawings"]:
            txt = (out_dir / "assets" / fname).read_text(encoding="utf-8")
            root = ET.fromstring(txt)
            assert root.tag.endswith("svg")

        pareto_svg = (out_dir / "assets" / "tolerance_and_pareto.svg").read_text(encoding="utf-8")
        # Both Case 1 and Case 3 must always show the ★ selected solution star marker
        assert "★ " in pareto_svg

        if case_dir == "case1_compact_mcu":
            rep_txt = (out_dir / "report.md").read_text(encoding="utf-8")
            for num in ("## 一、", "## 二、", "## 三、", "## 四、", "## 五、", "## 六、", "## 七、"):
                assert num in rep_txt
        if case_dir == "case3_can_flange":
            # Verify Level 2 relocation re-synced final shell_spec cutout by +3.0 mm
            ss = json.loads((out_dir / "shell_spec.json").read_text(encoding="utf-8"))
            j2_cut = next(c for c in ss["cutouts"] if c["designator"] == "J2")
            assert abs(float(j2_cut["center_on_face_cad_mm"][0]) - 3.0) < 0.05
            assert any(st["step"] == "re-sync(post-L2)" for st in summary["steps"])
            assert "★ nylon/flg" in pareto_svg
