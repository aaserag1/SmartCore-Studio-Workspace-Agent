"""Browser data locations and URL validation."""

from __future__ import annotations

import ipaddress
import os
from pathlib import Path
import re
from urllib.parse import urlparse


PROJECT_ROOT = Path(__file__).resolve().parent.parent

_BLOCKED_HOSTS = {
    "metadata.google.internal",
    "metadata.goog",
    "169.254.169.254",
}


def get_browser_media_dir(base_dir: Path | None = None) -> Path:
    data_dir = os.environ.get("SMARTCORE_DATA_DIR", "").strip()
    root = base_dir or (Path(data_dir) if data_dir else PROJECT_ROOT)
    target = root / ".smartcore" / "media" / "browser"
    target.mkdir(parents=True, exist_ok=True)
    return target


def get_browser_profile_dir(base_dir: Path | None = None) -> Path:
    data_dir = os.environ.get("SMARTCORE_DATA_DIR", "").strip()
    root = base_dir or (Path(data_dir) if data_dir else PROJECT_ROOT)
    target = root / ".smartcore" / "browser-profile"
    target.mkdir(parents=True, exist_ok=True)
    return target


def validate_browser_url(raw_url: str) -> str:
    """Validate and normalize a user/LLM-supplied browser URL safely."""
    candidate = raw_url.strip()
    if not candidate:
        raise ValueError("URL cannot be empty.")
    if re.match(
        r"^(javascript|data|vbscript|file|about|chrome|edge|blob):",
        candidate,
        re.IGNORECASE,
    ):
        scheme = candidate.split(":", 1)[0]
        raise ValueError(f"Unsupported URL scheme {scheme!r}. Only http/https are allowed.")
    if "://" not in candidate:
        candidate = f"https://{candidate}"

    parsed = urlparse(candidate)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme {parsed.scheme!r}. Only http/https are allowed.")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("URL must include a hostname.")
    if host in _BLOCKED_HOSTS:
        raise ValueError(f"Access to metadata host {host!r} is blocked.")

    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local:
            raise ValueError("Access to link-local IP addresses is blocked.")
    except ValueError as exc:
        if "link-local" in str(exc):
            raise

    return candidate
