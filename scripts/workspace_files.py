"""Workspace path validation, bounded reads, search and change previews."""

from __future__ import annotations

import difflib
import os
from pathlib import Path
import stat
import time
from typing import Any, Iterator


IGNORED_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "dist",
    "build",
    "release",
    ".smartcore",
    ".next",
    "target",
}

SENSITIVE_DIR_NAMES = {
    ".git",
    ".smartcore",
    ".ssh",
    ".gnupg",
    ".aws",
    ".azure",
    ".kube",
}

SENSITIVE_BASENAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    "id_rsa",
    "id_ed25519",
    ".npmrc",
    ".pypirc",
}

SENSITIVE_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".keystore")


def is_sensitive_file(path: Path) -> bool:
    name = path.name.lower()
    if name in SENSITIVE_BASENAMES or (name.startswith(".env.") and name != ".env.example"):
        return True
    return any(name.endswith(suffix) for suffix in SENSITIVE_SUFFIXES)


def validate_workspace_root(raw_path: str) -> Path:
    """Resolve and validate a user-chosen local workspace directory safely."""
    cleaned = raw_path.strip()
    if not cleaned or "\x00" in cleaned:
        raise ValueError("Workspace folder path cannot be empty.")

    candidate = Path(cleaned).expanduser().resolve()
    if not candidate.exists() or not candidate.is_dir():
        raise ValueError(f"Folder does not exist: {candidate}")

    # Block filesystem roots (e.g. '/', 'C:\\') and Windows OS directories
    if candidate.parent == candidate:
        raise ValueError("Refusing to mount the entire filesystem/drive root as a workspace.")
    lowered = str(candidate).lower().rstrip("\\/")
    win_root = os.environ.get("SystemRoot", "").strip().lower().rstrip("\\/")
    blocked_roots = {
        "c:\\windows",
        "c:\\program files",
        "c:\\program files (x86)",
        "/etc",
        "/usr",
        "/bin",
        "/system",
    }
    if win_root:
        blocked_roots.add(win_root)
    if lowered in blocked_roots or any(
        lowered.startswith(f"{blocked}\\") or lowered.startswith(f"{blocked}/")
        for blocked in blocked_roots
    ):
        raise ValueError(f"System directory cannot be used as a chat workspace: {candidate}")

    return candidate


def resolve_workspace_path(root: Path, rel_path: str, *, allow_sensitive: bool = False) -> Path:
    """Resolve a relative path strictly within workspace root."""
    cleaned = rel_path.strip()
    if not cleaned or "\x00" in cleaned:
        raise ValueError("File path cannot be empty.")

    target_rel = Path(cleaned)
    if target_rel.is_absolute():
        resolved = target_rel.resolve()
    else:
        resolved = (root / target_rel).resolve()

    _validate_resolved_path(root, resolved, rel_path, allow_sensitive=allow_sensitive)
    return resolved


def _validate_resolved_path(root: Path, resolved: Path, rel_path: str, *, allow_sensitive: bool) -> None:
    if not resolved.is_relative_to(root):
        raise ValueError(f"Path traversal outside workspace blocked: {rel_path!r}")

    if not allow_sensitive:
        rel_parts = [part.lower() for part in resolved.relative_to(root).parts]
        if any(part in SENSITIVE_DIR_NAMES for part in rel_parts):
            raise ValueError(f"Access to protected internal directory in {rel_path!r} is blocked.")
        if is_sensitive_file(resolved):
            raise ValueError(f"Access to sensitive secret/key file {resolved.name!r} is protected.")


def _workspace_children(root: Path, current: Path) -> Iterator[tuple[Path, os.stat_result]]:
    """Filter both tree and search entries before following any directory links."""
    try:
        with os.scandir(current) as children:
            for entry in children:
                child = current / entry.name
                if child.name.lower() in IGNORED_DIRS | SENSITIVE_DIR_NAMES or is_sensitive_file(child):
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0):
                        target = child.resolve(strict=True)
                        _validate_resolved_path(root, target, str(child), allow_sensitive=False)
                        info = target.stat()
                except (OSError, ValueError, RuntimeError):
                    continue
                if stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode):
                    yield child, info
    except OSError:
        return


def list_workspace_tree(
    root: Path,
    *,
    subpath: str = ".",
    max_entries: int = 250,
    max_depth: int = 5,
) -> dict[str, Any]:
    """List workspace directories and files while pruning build/secret folders."""
    start_dir = root if subpath.strip() in ("", ".") else resolve_workspace_path(root, subpath)
    if not start_dir.is_dir():
        raise ValueError(f"Directory not found: {subpath}")

    entries: list[dict[str, Any]] = []
    truncated = False

    def _walk(current: Path, depth: int) -> None:
        nonlocal truncated
        if depth > max_depth or len(entries) >= max_entries:
            truncated = len(entries) >= max_entries
            return

        children = sorted(
            _workspace_children(root, current),
            key=lambda item: (not stat.S_ISDIR(item[1].st_mode), item[0].name.lower()),
        )
        for child, info in children:
            if len(entries) >= max_entries:
                truncated = True
                return
            rel = child.relative_to(root).as_posix()
            is_dir = stat.S_ISDIR(info.st_mode)
            size = 0 if is_dir else info.st_size
            entries.append(
                {
                    "path": rel,
                    "name": child.name,
                    "kind": "dir" if is_dir else "file",
                    "size": size,
                    "depth": depth,
                }
            )
            if is_dir and depth < max_depth:
                _walk(child, depth + 1)

    _walk(start_dir, 0)
    return {
        "root": str(root),
        "name": root.name,
        "entries": entries,
        "truncated": truncated,
    }


def read_workspace_file(
    root: Path,
    rel_path: str,
    *,
    start_line: int = 1,
    end_line: int = 220,
    max_chars: int = 14000,
    max_scan_bytes: int | None = None,
) -> dict[str, Any]:
    """Read a bounded slice of a workspace text file."""
    target = resolve_workspace_path(root, rel_path)
    if not target.is_file():
        raise ValueError(f"File not found: {rel_path}")

    with target.open("rb") as source:
        raw_bytes = source.read() if max_scan_bytes is None else source.read(max_scan_bytes + 1)
    partial = max_scan_bytes is not None and len(raw_bytes) > max_scan_bytes
    if partial:
        raw_bytes = raw_bytes[:max_scan_bytes]
        # A short UTF-8 slice can end in the middle of a character or line.
        last_break = max(raw_bytes.rfind(b"\n"), raw_bytes.rfind(b"\r"))
        if last_break >= 0:
            raw_bytes = raw_bytes[:last_break + 1]
    if b"\x00" in raw_bytes[:2048]:
        raise ValueError(f"Binary file cannot be read as text: {rel_path}")

    text = raw_bytes.decode("utf-8", errors="replace")
    lines = text.splitlines()
    total_lines = len(lines)
    s_line = max(1, int(start_line))
    e_line = max(s_line, min(total_lines, int(end_line))) if total_lines > 0 else 0
    slice_lines = lines[s_line - 1 : e_line] if total_lines > 0 else []
    rendered = "\n".join(
        f"{idx}: {line}" for idx, line in enumerate(slice_lines, start=s_line)
    )
    truncated = partial
    if len(rendered) > max_chars:
        rendered = rendered[:max_chars] + "\n... [truncated]"
        truncated = True
    elif e_line < total_lines:
        truncated = True

    result = {
        "path": target.relative_to(root).as_posix(),
        "total_lines": total_lines,
        "start_line": s_line,
        "end_line": e_line,
        "content": rendered,
        "truncated": truncated,
    }
    if partial:
        result["scan_limited"] = True
        if s_line > total_lines:
            result["content"] = "Requested lines were beyond the bounded read window."
    return result


def search_workspace_text(
    root: Path,
    query: str,
    *,
    max_matches: int = 35,
    max_examined: int = 2_000,
    timeout_s: float = 4.0,
) -> dict[str, Any]:
    """Case-insensitive substring search across text files inside workspace root."""
    needle = query.strip()
    if not needle:
        raise ValueError("Search query cannot be empty.")
    lower_needle = needle.lower()
    matches: list[dict[str, Any]] = []
    examined = 0
    truncated = False
    deadline = time.monotonic() + timeout_s

    def _scan(current: Path, depth: int) -> None:
        nonlocal examined, truncated
        if depth > 6 or truncated:
            return
        for child, info in _workspace_children(root, current):
            if len(matches) >= max_matches or examined >= max_examined or time.monotonic() >= deadline:
                truncated = True
                return
            examined += 1
            if stat.S_ISDIR(info.st_mode):
                _scan(child, depth + 1)
                if truncated:
                    return
                continue
            if info.st_size > 512 * 1024:
                continue
            try:
                path = resolve_workspace_path(root, child.relative_to(root).as_posix())
                with path.open("rb") as source:
                    raw = source.read(512 * 1024 + 1)
            except (OSError, ValueError):
                continue
            if len(raw) > 512 * 1024 or b"\x00" in raw[:1024]:
                continue
            rel = child.relative_to(root).as_posix()
            for line_no, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), start=1):
                if lower_needle in line.lower():
                    matches.append(
                        {
                            "path": rel,
                            "line": line_no,
                            "preview": line.strip()[:220],
                        }
                    )
                    if len(matches) >= max_matches:
                        return

    _scan(root, 0)
    return {"query": needle, "matches": matches, "truncated": truncated or len(matches) >= max_matches}


def preview_file_write_diff(
    root: Path,
    rel_path: str,
    content: str,
) -> str:
    """Build a unified diff preview for creating or overwriting a workspace file."""
    target = resolve_workspace_path(root, rel_path)
    before = (
        target.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        if target.is_file()
        else []
    )
    after = content.splitlines(keepends=True)
    diff = list(
        difflib.unified_diff(
            before,
            after,
            fromfile=f"a/{rel_path}" if before else "/dev/null",
            tofile=f"b/{rel_path}",
            n=3,
        )
    )
    return ("".join(diff) or "(no textual changes)")[:8000]


def preview_file_edit_diff(
    root: Path,
    rel_path: str,
    target_text: str,
    replacement_text: str,
) -> tuple[str, str]:
    """Validate an edit replacement on a workspace file and return (updated_text, unified_diff)."""
    target = resolve_workspace_path(root, rel_path)
    if not target.is_file():
        raise ValueError(f"Cannot edit missing file: {rel_path}")
    # Decode bytes directly (no newline translation) and refuse lossy decoding,
    # so writing the result back preserves line endings and every other byte.
    try:
        original = target.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{rel_path} is not valid UTF-8; refusing to edit it.") from exc
    if not target_text:
        raise ValueError("Edit 'target' text cannot be empty.")
    if target_text not in original and "\r\n" in original:
        # Models usually emit LF snippets; match them against CRLF files.
        crlf_target = target_text.replace("\r\n", "\n").replace("\n", "\r\n")
        if crlf_target in original:
            target_text = crlf_target
            replacement_text = replacement_text.replace("\r\n", "\n").replace("\n", "\r\n")
    if target_text not in original:
        raise ValueError(f"Target snippet not found in {rel_path}.")
    updated = original.replace(target_text, replacement_text, 1)
    diff = "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
            n=3,
        )
    )
    return updated, (diff or "(no diff)")[:8000]
