"""Diagnostic sanitization and summary formatting for the Web Chat Bridge."""

from __future__ import annotations

import math
from typing import Any
from urllib.parse import urlparse, urlunparse


_ALLOWED_PROBE_GROUPS = ("input", "send", "response", "stop", "error")
_ALLOWED_PROBE_METRICS = ("total", "visible", "enabled", "matched")
_MAX_DIAGNOSTIC_ELAPSED_MS = 86_400_000
_MAX_DIAGNOSTIC_PROBE_COUNT = 1_000_000


def _bounded_int(val: Any, *, maximum: int) -> int | None:
    """Coerce a finite numeric/digit value to ``[0, maximum]``, rejecting bool/NaN/Inf."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, int):
        num: int | float = val
    elif isinstance(val, float):
        if not math.isfinite(val):
            return None
        num = val
    elif isinstance(val, str):
        text = val.strip()
        if not text or len(text) > 64:
            return None
        try:
            parsed = float(text)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(parsed):
            return None
        num = parsed
    else:
        return None
    if num <= 0:
        return 0
    return maximum if num >= maximum else int(num)


def _sanitize_diagnostic_url(raw_url: Any) -> str | None:
    """Strip credentials, query string, and fragment from diagnostic URLs."""
    if not isinstance(raw_url, str):
        return None
    text = raw_url.strip()
    if not text:
        return None
    try:
        parsed = urlparse(text)
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme == "about":
        path = parsed.path.strip()
        return f"about:{path}"[:300] if path else None
    if scheme not in ("http", "https"):
        return None
    host_port = parsed.netloc.rsplit("@", 1)[-1]
    if not host_port:
        return None
    return urlunparse((scheme, host_port, parsed.path, "", "", ""))[:300]


def _sanitize_diagnostics(raw: Any) -> dict[str, Any] | None:
    """Validate and bound diagnostic metadata attached to extension errors."""
    if not isinstance(raw, dict) or not raw:
        return None
    clean: dict[str, Any] = {}
    for key in ("stage", "adapter_id", "submit_mode", "reject_reason"):
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            clean[key] = val.strip()[:300]
    clean_url = _sanitize_diagnostic_url(raw.get("url"))
    if clean_url:
        clean["url"] = clean_url
    for key in ("saw_generating", "saw_reply_node", "confirmed_submission"):
        val = raw.get(key)
        if isinstance(val, bool):
            clean[key] = val
    elapsed = _bounded_int(raw.get("elapsed_ms"), maximum=_MAX_DIAGNOSTIC_ELAPSED_MS)
    if elapsed is not None:
        clean["elapsed_ms"] = elapsed
    raw_probes = raw.get("probes")
    if isinstance(raw_probes, dict) and raw_probes:
        probes: dict[str, dict[str, int]] = {}
        for group, counts in raw_probes.items():
            if not isinstance(group, str) or group not in _ALLOWED_PROBE_GROUPS or not isinstance(counts, dict):
                continue
            entry: dict[str, int] = {}
            for metric in _ALLOWED_PROBE_METRICS:
                bounded = _bounded_int(counts.get(metric), maximum=_MAX_DIAGNOSTIC_PROBE_COUNT)
                if bounded is not None:
                    entry[metric] = bounded
            if entry:
                probes[group] = entry
        if probes:
            clean["probes"] = probes
    return clean or None


def _format_diagnostics_summary(diag: dict[str, Any]) -> str:
    """Render a compact single-line diagnostic tag from sanitized failure metadata."""
    parts: list[str] = []
    for label, key in (
        ("stage", "stage"),
        ("adapter", "adapter_id"),
        ("reason", "reject_reason"),
        ("submit", "submit_mode"),
    ):
        if diag.get(key):
            parts.append(f"{label}={diag[key]}")
    for label, key in (
        ("gen", "saw_generating"),
        ("reply", "saw_reply_node"),
        ("confirmed", "confirmed_submission"),
    ):
        if key in diag:
            parts.append(f"{label}={1 if diag[key] else 0}")
    probes = diag.get("probes")
    if isinstance(probes, dict):
        for label, group, num_key in (
            ("in", "input", "visible"),
            ("send", "send", "enabled"),
            ("resp", "response", "visible"),
        ):
            grp = probes.get(group)
            if isinstance(grp, dict) and "total" in grp:
                parts.append(f"{label}={grp.get(num_key, 0)}/{grp['total']}")
        err_grp = probes.get("error")
        if isinstance(err_grp, dict) and "visible" in err_grp:
            parts.append(f"err={err_grp['visible']}")
    if "elapsed_ms" in diag:
        parts.append(f"{diag['elapsed_ms']}ms")
    return f"[diag: {' '.join(parts)}]" if parts else ""
