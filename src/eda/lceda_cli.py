"""Wrapper for JLCEDA Pro (`lceda-pro`) CLI operations.

Follows P1 probe findings in docs/03_eprj3_probe_notes.md:
- All CLI subcommands emit `{"ok": bool, "value": ..., "logs": [...], "durationMs": ...}` JSON envelopes.
- Headless sessions require polling getReadyState -> getAllPcbsInfo -> openDocument -> waitForDocumentReady.
- Always closes headless sessions via `session close --session <id> --destroy`.
"""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from mecheda.errors import ErrorCode, MechEDAError


def find_lceda_executable() -> str | None:
    exe = shutil.which("lceda-pro") or shutil.which("lceda-pro.exe")
    if exe:
        return exe
    fallback = Path(r"D:\lceda-pro\lceda-pro\lceda-pro.exe")
    return str(fallback) if fallback.exists() else None


def _parse_cli_envelope(stdout: str) -> dict[str, Any] | None:
    text = stdout.strip()
    if not text:
        return None
    try:
        obj = json.loads(text)
        if isinstance(obj, dict) and "ok" in obj:
            return obj
    except json.JSONDecodeError:
        pass
    for line in reversed(text.splitlines()):
        s = line.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                obj = json.loads(s)
                if isinstance(obj, dict) and "ok" in obj:
                    return obj
            except json.JSONDecodeError:
                continue
    return None


def _run_lceda(args: list[str], *, timeout_s: float = 45.0) -> subprocess.CompletedProcess[str]:
    exe = find_lceda_executable()
    if not exe:
        raise MechEDAError(
            ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
            "lceda-pro executable not found in PATH or default install location.",
        )
    try:
        proc = subprocess.run(
            [exe, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise MechEDAError(
            ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
            f"lceda-pro command timed out after {timeout_s}s: {' '.join(args)}",
            details={"args": args, "timeout_s": timeout_s},
        ) from exc
    except OSError as exc:
        raise MechEDAError(
            ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
            f"Failed to execute lceda-pro: {exc}",
            details={"exe": exe, "args": args},
        ) from exc

    if proc.returncode != 0 and not proc.stdout.strip() and not proc.stderr.strip():
        raise MechEDAError(
            ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
            "lceda-pro exited silently with non-zero code (restricted sandbox or GUI bridge unavailable).",
            details={"returncode": proc.returncode, "args": args},
        )
    return proc


def check_lceda_doctor() -> dict[str, Any]:
    """Run `lceda-pro doctor` and parse JSON envelope."""
    proc = _run_lceda(["doctor"], timeout_s=20.0)
    out = (proc.stdout + "\n" + proc.stderr).strip()
    env = _parse_cli_envelope(proc.stdout)
    if proc.returncode != 0 or (env is not None and not env.get("ok")):
        raise MechEDAError(
            ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
            f"lceda-pro doctor failed (rc={proc.returncode}): {out[:300]}",
            details={"returncode": proc.returncode, "output": out[:500]},
        )
    val = env.get("value", {}) if env else {}
    return {
        "available": True,
        "executable": find_lceda_executable(),
        "endpoint": val.get("endpoint") if isinstance(val, dict) else None,
        "connected": val.get("connected") if isinstance(val, dict) else None,
        "bridge_version": val.get("bridgeVersion") if isinstance(val, dict) else None,
    }


def format_validate_file(file_path: Path, *, lenient: bool = True) -> dict[str, Any]:
    """Run `lceda-pro format validate --file <path> [--lenient]` and unwrap JSON summary."""
    args = ["format", "validate", "--file", str(file_path.resolve())]
    if lenient:
        args.append("--lenient")
    proc = _run_lceda(args, timeout_s=30.0)
    out = (proc.stdout + "\n" + proc.stderr).strip()
    env = _parse_cli_envelope(proc.stdout)
    if env is None:
        raise MechEDAError(
            ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
            f"lceda-pro format validate did not return a JSON envelope (rc={proc.returncode}).",
            details={"returncode": proc.returncode, "output": out[:300]},
        )
    val = env.get("value", {}) if isinstance(env.get("value"), dict) else {}
    summary = val.get("summary", {}) if isinstance(val.get("summary"), dict) else {}
    errors = int(summary.get("error", 0))
    warnings = int(summary.get("warning", 0))
    passed = bool(env.get("ok")) and bool(val.get("ok")) and errors == 0
    return {
        "returncode": proc.returncode,
        "passed": passed,
        "error_count": errors,
        "warning_count": warnings,
        "by_code": summary.get("byCode", {}),
    }


def _invoke_on_active_pcb(
    project_path: Path,
    pcb_js_body: str,
    *,
    timeout_s: float = 90.0,
) -> Any:
    """Open .eprj3 headless, activate first PCB canvas, execute `pcb_js_body`, and destroy session."""
    open_proc = _run_lceda(
        ["open", "--path", str(project_path.resolve()), "--headless", "true"],
        timeout_s=45.0,
    )
    out = (open_proc.stdout + "\n" + open_proc.stderr).strip()
    env = _parse_cli_envelope(open_proc.stdout)
    if open_proc.returncode != 0 or not env or not env.get("ok"):
        raise MechEDAError(
            ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
            f"lceda-pro open failed (rc={open_proc.returncode}): {out[:300]}",
            details={"output": out[:500]},
        )

    val = env.get("value")
    session_id: str | None = None
    if isinstance(val, (str, int)):
        session_id = str(val)
    elif isinstance(val, dict):
        sid = val.get("sessionId") or val.get("session") or val.get("id")
        if sid is not None:
            session_id = str(sid)

    if not session_id:
        raise MechEDAError(
            ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
            f"Could not extract session ID from lceda-pro open envelope: {env}",
        )

    js_code = (
        "const sleep = (ms) => new Promise(r => setTimeout(r, ms));\n"
        "let lastState = 'unknown';\n"
        "for (let i = 0; i < 24; i++) {\n"
        "  lastState = await eda.dmt_Project.getReadyState();\n"
        "  if (lastState === 'ready') {\n"
        "    const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();\n"
        "    if (Array.isArray(pcbs) && pcbs.length > 0) {\n"
        "      const pcb = pcbs[0];\n"
        "      const tabId = await eda.dmt_EditorControl.openDocument(pcb.uuid);\n"
        "      const docReady = await eda.dmt_EditorControl.waitForDocumentReady(tabId, 15000);\n"
        "      if (!docReady) {\n"
        "        throw new Error('PCB document tab failed to reach ready state within 15s');\n"
        "      }\n"
        "      await sleep(300);\n"
        + pcb_js_body
        + "\n    }\n"
        "  }\n"
        "  await sleep(500);\n"
        "}\n"
        "throw new Error(`Project did not reach ready state within 12s (lastState=${lastState}; check login or OFFLINE mode)`);\n"
    )
    code_file: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
            tf.write(js_code)
            code_file = Path(tf.name)

        inv = _run_lceda(
            [
                "invoke",
                "--session",
                session_id,
                "--code-file",
                str(code_file),
                "--timeout",
                str(int(timeout_s * 1000)),
            ],
            timeout_s=timeout_s + 15.0,
        )
        inv_env = _parse_cli_envelope(inv.stdout)
        if inv.returncode != 0 or not inv_env or not inv_env.get("ok"):
            raise MechEDAError(
                ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
                f"lceda-pro invoke failed (rc={inv.returncode}): {(inv.stdout + inv.stderr)[:300]}",
            )
        return inv_env.get("value")
    finally:
        if code_file and code_file.exists():
            try:
                code_file.unlink()
            except OSError:
                pass
        try:
            _run_lceda(
                ["session", "close", "--session", session_id, "--destroy"],
                timeout_s=15.0,
            )
        except MechEDAError:
            pass


def run_headless_drc(project_path: Path, *, timeout_s: float = 90.0) -> dict[str, Any]:
    """Open .eprj3 headless, activate first PCB, run pcb_Drc.checkDetailed(), and close session."""
    pcb_body = """
      const drc = await eda.pcb_Drc.checkDetailed({ includeGroups: true });
      const violations = Array.isArray(drc?.violations) ? drc.violations : [];
      return {
        pcb_uuid: pcb.uuid,
        pcb_name: pcb.name || 'PCB1',
        violation_count: violations.length,
        groups: drc?.groups || null
      };
"""
    result = _invoke_on_active_pcb(project_path, pcb_body, timeout_s=timeout_s)
    if not isinstance(result, dict) or "violation_count" not in result:
        raise MechEDAError(
            ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
            f"Unexpected DRC payload from lceda-pro invoke: {result}",
        )
    return result


def export_live_pcba_data(
    project_path: Path,
    *,
    export_step_path: Path | None = None,
    timeout_s: float = 120.0,
) -> dict[str, Any]:
    """Extract live runtime component properties, DRC count, and optional 3D STEP via headless lceda-pro."""
    want_step = "true" if export_step_path is not None else "false"
    pcb_body = f"""
      const drc = await eda.pcb_Drc.checkDetailed({{ includeGroups: true }});
      const violations = Array.isArray(drc?.violations) ? drc.violations : [];
      const comps = await eda.pcb_PrimitiveComponent.getAll();
      const compData = [];
      for (const c of (Array.isArray(comps) ? comps : [])) {{
        let other = null;
        try {{ other = c.getState_OtherProperty ? c.getState_OtherProperty() : null; }} catch (_e) {{}}
        let m3d = null;
        try {{ m3d = c.getState_Model3D ? c.getState_Model3D() : null; }} catch (_e) {{}}
        compData.push({{
          designator: c.getState_Designator ? c.getState_Designator() : null,
          x_mil: c.getState_X ? c.getState_X() : null,
          y_mil: c.getState_Y ? c.getState_Y() : null,
          rotation_deg: c.getState_Rotation ? c.getState_Rotation() : 0,
          layer: c.getState_Layer ? c.getState_Layer() : 1,
          other_props: other || {{}},
          model_3d: m3d || null
        }});
      }}
      let stepBase64 = null;
      let stepError = null;
      if ({want_step}) {{
        try {{
          const stepFile = await eda.pcb_ManufactureData.get3DFile('board', 'step', ['Component Model'], 'Outfit', true);
          if (stepFile && typeof stepFile.arrayBuffer === 'function') {{
            const ab = await stepFile.arrayBuffer();
            const bytes = new Uint8Array(ab);
            let bin = '';
            const chunk = 0x8000;
            for (let off = 0; off < bytes.length; off += chunk) {{
              bin += String.fromCharCode.apply(null, bytes.subarray(off, off + chunk));
            }}
            stepBase64 = btoa(bin);
          }} else if (typeof stepFile === 'string' && stepFile.length > 0) {{
            stepBase64 = btoa(unescape(encodeURIComponent(stepFile)));
          }}
        }} catch (err) {{
          stepError = String(err && err.message ? err.message : err);
        }}
      }}
      return {{
        pcb_uuid: pcb.uuid,
        pcb_name: pcb.name || 'PCB1',
        initial_drc_error_count: violations.length,
        components: compData,
        step_base64: stepBase64,
        step_error: stepError
      }};
"""
    doc = check_lceda_doctor()
    result = _invoke_on_active_pcb(project_path, pcb_body, timeout_s=timeout_s)
    if not isinstance(result, dict):
        raise MechEDAError(
            ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
            f"Unexpected live PCBA payload from lceda-pro invoke: {result}",
        )

    written_step: str | None = None
    step_b64 = result.pop("step_base64", None)
    step_err = result.get("step_error")
    if export_step_path is not None:
        if isinstance(step_b64, str) and step_b64:
            export_step_path.parent.mkdir(parents=True, exist_ok=True)
            raw_bytes = base64.b64decode(step_b64)
            tmp_step = export_step_path.with_suffix(export_step_path.suffix + ".tmp")
            tmp_step.write_bytes(raw_bytes)
            tmp_step.replace(export_step_path)
            written_step = str(export_step_path.resolve())
        else:
            raise MechEDAError(
                ErrorCode.ERR_CAD_EXPORT_FAILED,
                f"lceda-pro --export-step failed to export PCBA STEP to '{export_step_path}': {step_err or 'empty STEP payload'}",
                details={"export_step_path": str(export_step_path), "step_error": step_err},
            )

    result["step_export_path"] = written_step
    result["lceda_cli_version"] = f"lceda-pro {doc.get('bridge_version') or 'live'}"
    return result
