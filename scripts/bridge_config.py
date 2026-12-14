"""Local bridge configuration, pairing and extension discovery."""

from __future__ import annotations

from datetime import datetime, timezone
import hmac
import json
import os
from pathlib import Path
import secrets
import sys
from typing import Any
import uuid

from bridge_adapters import DEFAULT_WEB_ADAPTERS
from browser_paths import validate_browser_url

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_LEGACY_GENERIC_RESPONSES = [
    "[data-message-author-role='assistant']",
    "[data-role='assistant']",
    ".assistant-message",
    ".markdown-body",
    "article",
]


def get_bridge_config_path(project_root: Path | None = None) -> Path:
    data_dir = os.environ.get("SMARTCORE_DATA_DIR", "").strip()
    root = project_root or (Path(data_dir) if data_dir else PROJECT_ROOT)
    return root / ".smartcore" / "bridge_config.json"


def get_extension_dir(project_root: Path = PROJECT_ROOT) -> Path:
    override = os.environ.get("SMARTCORE_EXTENSION_DIR", "").strip()
    candidates = [
        *( [Path(override)] if override else [] ),
        project_root / "extension",
        PROJECT_ROOT / "extension",
        Path(__file__).resolve().parent.parent / "extension",
    ]
    if getattr(sys, "frozen", False):
        exe_parent = Path(sys.executable).resolve().parent
        candidates.extend(
            [
                exe_parent.parent.parent / "extension",
                exe_parent.parent / "extension",
            ]
        )
    for candidate in candidates:
        if (candidate / "manifest.json").is_file():
            return candidate
    return candidates[0]


class BridgeConfigStore:
    """Persistent settings, pairing token, custom adapters, and outbound webhook config."""

    def __init__(self, config_path: Path | None = None) -> None:
        self.config_path = config_path or get_bridge_config_path()

    def load(self) -> dict[str, Any]:
        default_cfg = {
            "pairing_token": f"scb_{secrets.token_urlsafe(24)}",
            "webhook_url": "",
            "webhook_secret": "",
            "rate_limit_ms": 1500,
            "send_history": True,
            "custom_adapters": {},
        }
        if not self.config_path.is_file():
            self._save_raw(default_cfg)
            return default_cfg

        try:
            loaded = json.loads(self.config_path.read_text(encoding="utf-8"))
        except OSError:
            # Transient read failure (e.g. file briefly locked on Windows): never
            # overwrite the user's pairing token, adapters and webhook on it.
            return default_cfg
        except json.JSONDecodeError:
            # Genuinely corrupt: keep a copy for recovery before resetting.
            backup = self.config_path.with_suffix(
                f".corrupt-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}.json"
            )
            try:
                os.replace(self.config_path, backup)
            except OSError:
                return default_cfg
            self._save_raw(default_cfg)
            return default_cfg

        if not isinstance(loaded, dict):
            loaded = {}
        merged = {**default_cfg, **loaded}
        if not str(merged.get("pairing_token", "")).strip():
            merged["pairing_token"] = default_cfg["pairing_token"]
            self._save_raw(merged)
        if not isinstance(merged.get("custom_adapters"), dict):
            merged["custom_adapters"] = {}
        merged["rate_limit_ms"] = max(250, min(int(merged.get("rate_limit_ms", 1500)), 30000))
        merged["send_history"] = bool(merged.get("send_history", True))
        return merged

    def _save_raw(self, payload: dict[str, Any]) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic replace so a crash mid-write cannot leave a truncated config
        # (which load() would otherwise treat as corrupt).
        tmp_path = self.config_path.with_name(
            f".{self.config_path.name}.{uuid.uuid4().hex[:8]}.tmp"
        )
        try:
            tmp_path.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            os.replace(tmp_path, self.config_path)
        finally:
            tmp_path.unlink(missing_ok=True)

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        current = self.load()
        if "webhook_url" in patch:
            raw_url = str(patch["webhook_url"] or "").strip()
            current["webhook_url"] = validate_browser_url(raw_url) if raw_url else ""
        if "webhook_secret" in patch:
            current["webhook_secret"] = str(patch["webhook_secret"] or "").strip()
        if "rate_limit_ms" in patch and patch["rate_limit_ms"] is not None:
            current["rate_limit_ms"] = max(250, min(int(patch["rate_limit_ms"]), 30000))
        if "send_history" in patch and patch["send_history"] is not None:
            current["send_history"] = bool(patch["send_history"])
        self._save_raw(current)
        return current

    def rotate_token(self) -> str:
        current = self.load()
        token = f"scb_{secrets.token_urlsafe(24)}"
        current["pairing_token"] = token
        self._save_raw(current)
        return token

    def verify_token(self, candidate: str | None) -> bool:
        if not candidate:
            return False
        expected = str(self.load().get("pairing_token", "")).strip()
        if not expected:
            return False
        return hmac.compare_digest(expected, candidate.strip())

    def get_adapters(self) -> dict[str, dict[str, Any]]:
        cfg = self.load()
        merged = {k: dict(v) for k, v in DEFAULT_WEB_ADAPTERS.items()}
        for adapter_id, custom_spec in cfg.get("custom_adapters", {}).items():
            if not isinstance(custom_spec, dict):
                continue
            clean_id = str(adapter_id).strip().lower()
            if not clean_id:
                continue
            base = dict(merged.get(clean_id, DEFAULT_WEB_ADAPTERS["custom"]))
            base.update(custom_spec)
            # Older Studio builds persisted the whole Generic adapter when it
            # was saved, including the default selectors. Upgrade that exact
            # defaults list while preserving lists configured by the user.
            if clean_id == "custom" and base.get("response_selectors") == _LEGACY_GENERIC_RESPONSES:
                base["response_selectors"] = DEFAULT_WEB_ADAPTERS["custom"]["response_selectors"]
            base["id"] = clean_id
            base["builtin"] = clean_id in DEFAULT_WEB_ADAPTERS
            merged[clean_id] = base
        return merged

    def save_adapter(self, adapter_id: str, spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
        clean_id = "".join(
            ch for ch in adapter_id.strip().lower() if ch.isalnum() or ch in ("-", "_")
        )
        if not clean_id:
            raise ValueError("Adapter ID must contain letters or digits.")
        current = self.load()
        custom = dict(current.get("custom_adapters", {}))
        existing = dict(
            DEFAULT_WEB_ADAPTERS.get(clean_id, DEFAULT_WEB_ADAPTERS["custom"])
        )
        existing.update(custom.get(clean_id, {}))
        url_val = str(spec.get("url") or existing.get("url") or "https://example.com").strip()
        existing.update(
            {
                "id": clean_id,
                "name": str(spec.get("name") or existing.get("name") or clean_id).strip(),
                "url": validate_browser_url(url_val),
                "host_patterns": [
                    str(p).strip()
                    for p in (spec.get("host_patterns") or existing.get("host_patterns") or [])
                    if str(p).strip()
                ],
                "input_selectors": [
                    str(s).strip()
                    for s in (spec.get("input_selectors") or existing.get("input_selectors") or [])
                    if str(s).strip()
                ],
                "send_selectors": [
                    str(s).strip()
                    for s in (spec.get("send_selectors") or existing.get("send_selectors") or [])
                    if str(s).strip()
                ],
                "response_selectors": [
                    str(s).strip()
                    for s in (spec.get("response_selectors") or existing.get("response_selectors") or [])
                    if str(s).strip()
                ],
                "stop_selectors": [
                    str(s).strip()
                    for s in (spec.get("stop_selectors") or existing.get("stop_selectors") or [])
                    if str(s).strip()
                ],
                "error_selectors": [
                    str(s).strip()
                    for s in (
                        spec["error_selectors"]
                        if "error_selectors" in spec and spec["error_selectors"] is not None
                        else (existing.get("error_selectors") or [])
                    )
                    if str(s).strip()
                ],
                "submit_on_enter": bool(spec.get("submit_on_enter", existing.get("submit_on_enter", True))),
            }
        )
        for field_name in ("attachment_input_selectors", "attachment_button_selectors", "attachment_ready_selectors"):
            if field_name in spec and spec[field_name] is not None:
                existing[field_name] = [str(value).strip() for value in spec[field_name] if str(value).strip()]
        if "single_container" in spec:
            existing["single_container"] = bool(spec["single_container"])
        custom[clean_id] = existing
        current["custom_adapters"] = custom
        self._save_raw(current)
        return self.get_adapters()
