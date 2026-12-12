"""Read-only machine information, process lists and directory listings."""

from __future__ import annotations

import csv
import io
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import string
import subprocess
from typing import Any

from computer_paths import _is_blocked_os_path, _safe_expand_path, _safe_home_dir


def _get_windows_memory_mb() -> tuple[int, int] | tuple[None, None]:
    if os.name != "nt":
        return None, None
    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        mem = MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            mb = 1024 * 1024
            return int(mem.ullTotalPhys // mb), int(mem.ullAvailPhys // mb)
    except Exception:
        pass
    return None, None


def get_system_info() -> dict[str, Any]:
    """Return safe, read-only local machine summary and common directories."""
    home = _safe_home_dir()
    user_dirs: dict[str, str] = {"home": str(home)}
    for label, sub in (
        ("desktop", home / "Desktop"),
        ("downloads", home / "Downloads"),
        ("documents", home / "Documents"),
    ):
        if sub.is_dir():
            user_dirs[label] = str(sub)
        elif (home / "OneDrive" / sub.name).is_dir():
            user_dirs[label] = str(home / "OneDrive" / sub.name)

    drives: list[dict[str, Any]] = []
    if os.name == "nt":
        for letter in string.ascii_uppercase:
            root = f"{letter}:\\"
            if os.path.exists(root):
                try:
                    usage = shutil.disk_usage(root)
                    gb = 1024 ** 3
                    drives.append(
                        {
                            "mount": root,
                            "total_gb": round(usage.total / gb, 1),
                            "free_gb": round(usage.free / gb, 1),
                        }
                    )
                except Exception:
                    continue
    else:
        usage = shutil.disk_usage("/")
        gb = 1024 ** 3
        drives.append(
            {
                "mount": "/",
                "total_gb": round(usage.total / gb, 1),
                "free_gb": round(usage.free / gb, 1),
            }
        )

    total_ram_mb, avail_ram_mb = _get_windows_memory_mb()
    available_tools = [
        tool
        for tool in ("python", "node", "git", "powershell", "pwsh", "code")
        if shutil.which(tool)
    ]

    return {
        "os": platform.system(),
        "os_release": platform.release(),
        "machine": platform.machine(),
        "hostname": socket.gethostname(),
        "cpu_count": os.cpu_count() or 1,
        "total_ram_mb": total_ram_mb,
        "available_ram_mb": avail_ram_mb,
        "cwd": str(Path.cwd()),
        "user_dirs": user_dirs,
        "drives": drives,
        "tools": available_tools,
    }


def list_processes(limit: int = 35) -> list[dict[str, Any]]:
    """Return active non-sensitive OS processes sorted by memory usage."""
    items: list[dict[str, Any]] = []
    if os.name == "nt":
        proc = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            check=False,
        )
        if proc.returncode == 0:
            reader = csv.reader(io.StringIO(proc.stdout))
            for row in reader:
                if len(row) < 5:
                    continue
                name = row[0].strip()
                try:
                    pid = int(row[1].strip())
                except ValueError:
                    continue
                mem_digits = re.sub(r"[^\d]", "", row[4])
                mem_kb = int(mem_digits) if mem_digits else 0
                items.append(
                    {
                        "name": name,
                        "pid": pid,
                        "session": row[2].strip(),
                        "memory_mb": round(mem_kb / 1024.0, 1),
                    }
                )
    else:
        proc = subprocess.run(
            ["ps", "-eo", "pid,comm,rss"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            check=False,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines()[1:]:
                parts = line.split()
                if len(parts) < 3:
                    continue
                try:
                    pid = int(parts[0])
                    rss_kb = int(parts[-1])
                except ValueError:
                    continue
                items.append(
                    {
                        "name": " ".join(parts[1:-1]),
                        "pid": pid,
                        "session": "user",
                        "memory_mb": round(rss_kb / 1024.0, 1),
                    }
                )

    items.sort(key=lambda entry: float(entry.get("memory_mb", 0.0)), reverse=True)
    return items[: max(1, min(limit, 100))]


def list_os_directory(raw_path: str | None = None, *, max_entries: int = 120) -> dict[str, Any]:
    """List non-sensitive entries in a readable OS directory."""
    target = _safe_expand_path(raw_path) if raw_path else _safe_home_dir().resolve()
    if not target.exists() or not target.is_dir():
        raise ValueError(f"Directory does not exist: {target}")
    if _is_blocked_os_path(target):
        raise ValueError(f"Access to sensitive directory is blocked: {target.name}")

    entries: list[dict[str, Any]] = []
    truncated = False
    try:
        children = sorted(
            target.iterdir(),
            key=lambda p: (not p.is_dir(), p.name.lower()),
        )
    except PermissionError as exc:
        raise ValueError(f"Permission denied listing {target}") from exc

    for child in children:
        if _is_blocked_os_path(child):
            continue
        is_dir = child.is_dir()
        size = 0
        if not is_dir:
            try:
                size = int(child.stat().st_size)
            except OSError:
                size = 0
        entries.append(
            {
                "name": child.name,
                "path": str(child),
                "kind": "dir" if is_dir else "file",
                "size": size,
            }
        )
        if len(entries) >= max_entries:
            truncated = True
            break

    return {
        "root": str(target),
        "entries": entries,
        "truncated": truncated,
    }
