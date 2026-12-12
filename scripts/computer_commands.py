"""Terminal risk classification, command execution and application launching."""

from __future__ import annotations

import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
from typing import Any
import webbrowser

from browser_paths import validate_browser_url
from command_runner import CommandCancelledError, CommandTimeoutError, run_command_blocking
from computer_paths import _is_blocked_os_path, _resolve_powershell_exe, _safe_expand_path, _safe_home_dir


QUICK_APPS: dict[str, dict[str, str]] = {
    "notepad": {
        "id": "notepad",
        "name": "Notepad",
        "command": "notepad.exe" if os.name == "nt" else "xdg-open",
        "description": "Windows plain text editor",
    },
    "calc": {
        "id": "calc",
        "name": "Calculator",
        "command": "calc.exe" if os.name == "nt" else "xcalc",
        "description": "Desktop calculator",
    },
    "explorer": {
        "id": "explorer",
        "name": "File Explorer",
        "command": "explorer.exe" if os.name == "nt" else "xdg-open",
        "description": "Open folders and files",
    },
    "powershell": {
        "id": "powershell",
        "name": "PowerShell",
        "command": "powershell.exe" if os.name == "nt" else "sh",
        "description": "Windows PowerShell console",
    },
    "cmd": {
        "id": "cmd",
        "name": "Command Prompt",
        "command": "cmd.exe" if os.name == "nt" else "sh",
        "description": "Classic Windows CMD shell",
    },
    "wt": {
        "id": "wt",
        "name": "Windows Terminal",
        "command": "wt.exe" if os.name == "nt" else "x-terminal-emulator",
        "description": "Modern tabbed terminal",
    },
    "code": {
        "id": "code",
        "name": "VS Code",
        "command": "code",
        "description": "Visual Studio Code editor",
    },
    "mspaint": {
        "id": "mspaint",
        "name": "Paint",
        "command": "mspaint.exe" if os.name == "nt" else "gimp",
        "description": "Quick image viewer/editor",
    },
    "taskmgr": {
        "id": "taskmgr",
        "name": "Task Manager",
        "command": "taskmgr.exe" if os.name == "nt" else "top",
        "description": "Inspect live CPU & memory usage",
    },
}

HIGH_RISK_COMMAND_PATTERNS = (
    re.compile(r"\brm\s+-[a-z]*r[a-z]*f?\s+(/|~|\*)", re.IGNORECASE),
    re.compile(r"\b(format|diskpart|cipher\s+/w|bcdedit)\b", re.IGNORECASE),
    re.compile(r"\b(shutdown|stop-computer|restart-computer)\b", re.IGNORECASE),
    re.compile(r"\breg\s+delete\b", re.IGNORECASE),
    re.compile(r"\b(del|erase|rmdir|rd)\s+.*(/s|/q).*[a-z]:\\", re.IGNORECASE),
    re.compile(r"\bremove-item\b.*-recurse", re.IGNORECASE),
)


def assess_terminal_risk(command: str) -> str:
    """Classify potentially destructive shell commands for human review badges."""
    text = command.strip()
    if any(pat.search(text) for pat in HIGH_RISK_COMMAND_PATTERNS):
        return "high"
    return "normal"


def _resolve_cwd(raw_cwd: str | None) -> Path:
    if not raw_cwd or not str(raw_cwd).strip():
        return _safe_home_dir()
    candidate = _safe_expand_path(str(raw_cwd))
    if not candidate.exists() or not candidate.is_dir():
        raise ValueError(f"Working directory does not exist: {candidate}")
    if _is_blocked_os_path(candidate):
        raise ValueError(f"Refusing sensitive working directory: {candidate}")
    return candidate


def run_terminal_command(
    command: str,
    *,
    cwd: str | None = None,
    timeout_s: int = 25,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Run a user-approved shell/PowerShell command with bounded output and timeout.

    With ``run_id`` the run is registered in ``command_runner`` so the Studio can
    stream its output live and cancel it (raises CommandCancelledError then).
    """
    cmd_text = str(command or "").strip()
    if not cmd_text:
        raise ValueError("Terminal command cannot be empty.")
    work_dir = _resolve_cwd(cwd)
    bounded_timeout = max(1, min(int(timeout_s), 60))

    if os.name == "nt":
        argv = [
            _resolve_powershell_exe(),
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            cmd_text,
        ]
    else:
        argv = ["/bin/sh", "-c", cmd_text]

    result = run_command_blocking(
        argv,
        cwd=work_dir,
        shell=False,
        timeout_s=bounded_timeout,
        run_id=run_id,
    )
    combined = result.combined()
    if result.cancelled:
        raise CommandCancelledError("Command was cancelled by the user.", combined)
    if result.timed_out:
        raise CommandTimeoutError(f"Command timed out after {bounded_timeout} seconds.", combined)
    return {
        "command": cmd_text,
        "cwd": str(work_dir),
        "returncode": int(result.returncode if result.returncode is not None else -1),
        "output": combined or f"(exit code {result.returncode})",
    }


def launch_application_or_target(
    *,
    app: str | None = None,
    path: str | None = None,
    url: str | None = None,
    args: list[str] | None = None,
) -> dict[str, Any]:
    """Launch an approved desktop app, local file/folder, or validated web URL."""
    clean_url = str(url or "").strip()
    clean_path = str(path or "").strip()
    clean_app = str(app or "").strip()
    extra_args = [str(a) for a in (args or []) if str(a).strip()]

    if clean_url:
        normalized = validate_browser_url(clean_url)
        opened = webbrowser.open(normalized, new=2)
        if not opened and os.name == "nt":
            os.startfile(normalized)  # type: ignore[attr-defined]
        return {"target": normalized, "kind": "url", "launched": True}

    if clean_path:
        target = _safe_expand_path(clean_path)
        if not target.exists():
            raise ValueError(f"Target path does not exist: {target}")
        if _is_blocked_os_path(target):
            raise ValueError(f"Opening sensitive path is blocked: {target.name}")
        if os.name == "nt":
            os.startfile(str(target))  # type: ignore[attr-defined]
        else:
            opener = "open" if platform.system() == "Darwin" else "xdg-open"
            subprocess.Popen([opener, str(target)], start_new_session=True)
        return {"target": str(target), "kind": "path", "launched": True}

    if not clean_app:
        raise ValueError("Provide an app name, path, or URL to open.")

    preset = QUICK_APPS.get(clean_app.lower())
    cmd_name = preset["command"] if preset else clean_app
    resolved_exe = shutil.which(cmd_name)
    if not resolved_exe:
        cand = _safe_expand_path(cmd_name)
        if cand.is_file() and not _is_blocked_os_path(cand):
            resolved_exe = str(cand)
        elif os.name == "nt" and not Path(cmd_name).suffix:
            resolved_exe = shutil.which(f"{cmd_name}.exe")

    if not resolved_exe:
        raise ValueError(f"Application executable not found on PATH: {cmd_name}")

    popen_kwargs: dict[str, Any] = {
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        )
    else:
        popen_kwargs["start_new_session"] = True

    subprocess.Popen([resolved_exe, *extra_args], **popen_kwargs)
    return {
        "target": resolved_exe,
        "kind": "app",
        "app_id": preset["id"] if preset else clean_app,
        "launched": True,
    }
