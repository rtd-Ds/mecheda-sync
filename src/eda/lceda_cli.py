"""Wrapper for JLCEDA Pro (`lceda-pro`) CLI operations.

Follows P1 probe findings in docs/03_eprj3_probe_notes.md:
- Subprocess capture_output=True reads stdout reliably on Windows.
- Headless sessions require polling getReadyState -> getAllPcbsInfo -> openDocument -> waitForDocumentReady.
- Always closes headless sessions via `session close --session <id> --destroy`.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from mecheda.errors import ErrorCode, MechEDAError


def find_lceda_executable() -> str | None:
    exe = shutil.which("lceda-pro") or shutil.which("lceda-pro.exe")
    if exe:
        return exe
    fallback = Path(r"D:\lceda-pro\lceda-pro\lceda-pro.exe")
    return str(fallback) if fallback.exists() else None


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
            "lceda-pro exited silently with non-zero code (likely restricted sandbox or GUI bridge unavailable).",
            details={"returncode": proc.returncode, "args": args},
        )
    return proc


def check_lceda_doctor() -> dict[str, Any]:
    """Run `lceda-pro doctor` and parse version/readiness."""
    proc = _run_lceda(["doctor"], timeout_s=20.0)
    out = (proc.stdout + "\n" + proc.stderr).strip()
    if proc.returncode != 0:
        raise MechEDAError(
            ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
            f"lceda-pro doctor failed (rc={proc.returncode}): {out[:300]}",
            details={"returncode": proc.returncode, "output": out[:500]},
        )
    version = None
    for line in out.splitlines():
        if "version" in line.lower() and not version:
            version = line.strip()
    return {
        "available": True,
        "executable": find_lceda_executable(),
        "version_line": version or "detected",
        "raw_output": out,
    }


def format_validate_file(file_path: Path, *, lenient: bool = True) -> dict[str, Any]:
    """Run `lceda-pro format validate --file <path> [--lenient]` and parse JSON summary."""
    args = ["format", "validate", "--file", str(file_path)]
    if lenient:
        args.append("--lenient")
    proc = _run_lceda(args, timeout_s=30.0)
    out = (proc.stdout + "\n" + proc.stderr).strip()
    errors = 0
    warnings = 0
    passed = proc.returncode == 0
    try:
        parsed = json.loads(proc.stdout.strip())
        val = parsed.get("value", {}) if isinstance(parsed, dict) else {}
        summary = val.get("summary", {}) if isinstance(val, dict) else {}
        errors = int(summary.get("error", 0))
        warnings = int(summary.get("warning", 0))
        passed = bool(val.get("ok", False)) and errors == 0
    except (json.JSONDecodeError, TypeError, ValueError):
        pass
    return {
        "returncode": proc.returncode,
        "passed": passed,
        "error_count": errors,
        "warning_count": warnings,
        "raw_output": out,
    }


def run_headless_drc(project_path: Path, *, timeout_s: float = 90.0) -> dict[str, Any]:
    """Open .eprj3 headless, activate first PCB, run pcb_Drc.checkDetailed(), and close session."""
    open_proc = _run_lceda(
        ["open", "--path", str(project_path), "--headless", "true"],
        timeout_s=45.0,
    )
    out = (open_proc.stdout + "\n" + open_proc.stderr).strip()
    if open_proc.returncode != 0:
        raise MechEDAError(
            ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
            f"lceda-pro open failed (rc={open_proc.returncode}): {out[:300]}",
            details={"output": out[:500]},
        )

    session_id = None
    for line in out.splitlines():
        if "session" in line.lower():
            # Try JSON or key=value extraction
            try:
                parsed = json.loads(line)
                if isinstance(parsed, dict) and parsed.get("session"):
                    session_id = str(parsed["session"])
                    break
            except json.JSONDecodeError:
                pass
            for token in line.replace(":", " ").replace('"', " ").split():
                if len(token) >= 8 and token.isalnum() and token.lower() != "session":
                    session_id = token

    if not session_id:
        # Try parsing whole stdout as JSON
        try:
            parsed = json.loads(open_proc.stdout)
            if isinstance(parsed, dict):
                session_id = str(parsed.get("sessionId") or parsed.get("session") or "")
        except json.JSONDecodeError:
            pass

    if not session_id:
        raise MechEDAError(
            ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
            f"Could not determine headless session ID from lceda-pro open output: {out[:300]}",
            details={"output": out[:500]},
        )

    js_code = r"""
async function main() {
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  for (let i = 0; i < 40; i++) {
    const st = await eda.dmt_Project.getReadyState();
    const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
    if (st === 'ready' && Array.isArray(pcbs) && pcbs.length > 0) {
      const pcb = pcbs[0];
      const tabId = await eda.dmt_EditorControl.openDocument(pcb.uuid);
      await eda.dmt_EditorControl.waitForDocumentReady(tabId);
      await sleep(500);
      const drc = await eda.pcb_Drc.checkDetailed({ includeGroups: true });
      const violations = Array.isArray(drc?.violations) ? drc.violations : [];
      return {
        pcb_uuid: pcb.uuid,
        pcb_name: pcb.name || 'PCB1',
        violation_count: violations.length,
        groups: drc?.groups || null
      };
    }
    await sleep(500);
  }
  throw new Error('Timed out waiting for project ready / PCB list');
}
return await main();
"""
    try:
        inv = _run_lceda(
            [
                "invoke",
                "--session",
                session_id,
                "--code",
                js_code,
                "--timeout",
                str(int(timeout_s * 1000)),
            ],
            timeout_s=timeout_s + 10.0,
        )
        inv_out = inv.stdout.strip()
        if inv.returncode != 0:
            raise MechEDAError(
                ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
                f"lceda-pro invoke DRC failed (rc={inv.returncode}): {(inv.stdout + inv.stderr)[:300]}",
            )
        try:
            data = json.loads(inv_out)
        except json.JSONDecodeError:
            # Extract last JSON line if prefixed by logs
            data = None
            for line in reversed(inv_out.splitlines()):
                line = line.strip()
                if line.startswith("{") and line.endswith("}"):
                    try:
                        data = json.loads(line)
                        break
                    except json.JSONDecodeError:
                        continue
            if data is None:
                raise MechEDAError(
                    ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE,
                    f"Unparseable DRC invoke output: {inv_out[:300]}",
                )
        return data if isinstance(data, dict) else {"raw": data}
    finally:
        try:
            _run_lceda(
                ["session", "close", "--session", session_id, "--destroy"],
                timeout_s=15.0,
            )
        except MechEDAError:
            pass
