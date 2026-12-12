"""Shared local OS path checks and PowerShell discovery."""

from __future__ import annotations

import os
from pathlib import Path
import shutil

from workspace_files import is_sensitive_file


BLOCKED_OS_DIR_NAMES = {
    ".ssh",
    ".gnupg",
    ".aws",
    ".azure",
    ".kube",
    "node_modules",
    ".venv",
    "__pycache__",
}

BLOCKED_OS_SUBPATHS = (
    ("google", "chrome", "user data"),
    ("microsoft", "edge", "user data"),
)


def _is_blocked_os_path(path: Path) -> bool:
    parts_lower = [part.lower() for part in path.parts]
    if any(part in BLOCKED_OS_DIR_NAMES for part in parts_lower):
        return True
    for seq in BLOCKED_OS_SUBPATHS:
        seq_len = len(seq)
        for i in range(max(0, len(parts_lower) - seq_len + 1)):
            if tuple(parts_lower[i : i + seq_len]) == seq:
                return True
    return is_sensitive_file(path)


def _safe_home_dir() -> Path:
    try:
        return Path.home()
    except RuntimeError:
        fallback = os.environ.get("USERPROFILE") or os.environ.get("HOME") or os.environ.get("SMARTCORE_DATA_DIR") or os.getcwd()
        return Path(fallback).resolve()


def _safe_expand_path(raw_path: str) -> Path:
    text = str(raw_path).strip()
    if text.startswith("~"):
        home = str(_safe_home_dir())
        text = home + text[1:]
    return Path(text).resolve()


def _resolve_powershell_exe() -> str:
    found = shutil.which("powershell.exe") or shutil.which("powershell")
    if found:
        return found
    win_root = os.environ.get("SystemRoot") or r"C:\Windows"
    fallback = Path(win_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    return str(fallback) if fallback.is_file() else "powershell.exe"
