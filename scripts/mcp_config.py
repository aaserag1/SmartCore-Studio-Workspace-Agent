"""Validate MCP settings and persist server definitions and launch trust."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import threading
from typing import Any


SERVER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
ENV_REF_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
TRANSPORTS = ("stdio", "http", "sse")
MAX_CALL_TIMEOUT_S = 900.0


class McpError(RuntimeError):
    """User-facing MCP failure (bad config, connection error, tool failure)."""


def _str_map(raw: Any, field_name: str) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError(f"`{field_name}` must be an object of string values.")
    return {str(k): str(v) for k, v in raw.items()}


def normalize_server_config(raw: Any) -> dict[str, Any]:
    """Validate one ``mcpServers`` entry and return it in canonical form."""
    if not isinstance(raw, dict):
        raise ValueError("Server config must be a JSON object.")
    kind = str(raw.get("type") or raw.get("transport") or "").strip().lower()
    if kind in ("streamable-http", "streamable_http", "streamablehttp", "https"):
        kind = "http"
    if not kind:
        kind = "stdio" if raw.get("command") else "http" if raw.get("url") else ""
    if kind not in TRANSPORTS:
        raise ValueError("Set `command` for a local (stdio) server or `url` for a remote server.")

    cfg: dict[str, Any] = {"type": kind}
    if kind == "stdio":
        command = str(raw.get("command") or "").strip()
        if not command:
            raise ValueError("A stdio server needs a `command`.")
        args = raw.get("args") or []
        if not isinstance(args, list):
            raise ValueError("`args` must be a list of strings.")
        cfg.update(command=command, args=[str(a) for a in args], env=_str_map(raw.get("env"), "env"))
        cwd = str(raw.get("cwd") or "").strip()
        if cwd:
            cfg["cwd"] = cwd
    else:
        url = str(raw.get("url") or "").strip()
        if not re.match(r"^https?://[^\s]+$", url, re.IGNORECASE):
            raise ValueError("A remote server needs an http(s) `url`.")
        cfg.update(url=url, headers=_str_map(raw.get("headers"), "headers"))

    timeout = raw.get("timeout")
    if timeout not in (None, ""):
        try:
            seconds = float(timeout)
        except (TypeError, ValueError) as exc:
            raise ValueError("`timeout` must be a number of seconds.") from exc
        cfg["timeout"] = max(1.0, min(seconds, MAX_CALL_TIMEOUT_S))
    allow = raw.get("alwaysAllow") or []
    if not isinstance(allow, list):
        raise ValueError("`alwaysAllow` must be a list of tool names.")
    cfg["alwaysAllow"] = sorted({str(name) for name in allow if str(name).strip()})
    cfg["disabled"] = bool(raw.get("disabled", False))
    description = str(raw.get("description") or "").strip()
    if description:
        cfg["description"] = description[:300]
    return cfg


def launch_fingerprint(cfg: dict[str, Any]) -> str:
    """Hash everything that decides what runs or where requests go."""
    launch = {key: cfg.get(key) for key in ("type", "command", "args", "cwd", "env", "url")}
    return hashlib.sha256(json.dumps(launch, sort_keys=True).encode("utf-8")).hexdigest()


def resolve_env_refs(values: dict[str, str], env_map: dict[str, str]) -> dict[str, str]:
    missing: list[str] = []

    def _sub(match: re.Match[str]) -> str:
        name = match.group(1)
        value = env_map.get(name) or os.environ.get(name)
        if value is None or value == "":
            missing.append(name)
            return ""
        return value

    resolved = {key: ENV_REF_RE.sub(_sub, value) for key, value in values.items()}
    if missing:
        raise McpError(
            "Missing secret(s) " + ", ".join(sorted(set(missing))) + ". Add them in the Key Vault (.env)."
        )
    return resolved


def parse_import_payload(text: str) -> dict[str, Any]:
    """Accept ``{"mcpServers": {...}}``, ``{"servers": {...}}`` or a bare name→config map."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object.")
    servers = data.get("mcpServers") or data.get("servers") or data
    if not isinstance(servers, dict) or not servers:
        raise ValueError("No servers found. Paste an `mcpServers` object.")
    return servers


class McpConfigStore:
    """``mcp_servers.json`` (user-editable) plus trust fingerprints kept separately."""

    def __init__(self, data_root: Path) -> None:
        base = data_root / ".smartcore"
        self.config_path = base / "mcp_servers.json"
        self.state_path = base / "mcp_state.json"
        self._lock = threading.RLock()

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _write_json(path: Path, data: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    def _raw_document(self) -> dict[str, Any]:
        doc = self._read_json(self.config_path)
        if not isinstance(doc.get("mcpServers"), dict):
            doc["mcpServers"] = {}
        return doc

    def raw_servers(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._raw_document()["mcpServers"])

    def servers(self) -> dict[str, dict[str, Any]]:
        """Normalized configs; invalid entries are reported via an ``error`` key."""
        result: dict[str, dict[str, Any]] = {}
        for name, raw in self.raw_servers().items():
            try:
                result[name] = normalize_server_config(raw)
            except ValueError as exc:
                result[name] = {"type": "invalid", "error": str(exc), "disabled": True, "alwaysAllow": []}
        return result

    def get(self, name: str) -> dict[str, Any]:
        cfg = self.servers().get(name)
        if cfg is None:
            raise KeyError(name)
        if cfg.get("type") == "invalid":
            raise McpError(f"Server {name!r} has an invalid config: {cfg['error']}")
        return cfg

    def _trusted(self) -> dict[str, str]:
        state = self._read_json(self.state_path)
        trusted = state.get("trusted")
        return {str(k): str(v) for k, v in trusted.items()} if isinstance(trusted, dict) else {}

    def _set_trusted(self, name: str, fingerprint: str | None) -> None:
        state = self._read_json(self.state_path)
        trusted = self._trusted()
        if fingerprint is None:
            trusted.pop(name, None)
        else:
            trusted[name] = fingerprint
        state["trusted"] = trusted
        self._write_json(self.state_path, state)

    def is_trusted(self, name: str, cfg: dict[str, Any]) -> bool:
        return self._trusted().get(name) == launch_fingerprint(cfg)

    def save(self, name: str, raw: dict[str, Any], *, trust: bool, previous_name: str | None = None) -> dict[str, Any]:
        if not SERVER_NAME_RE.match(name):
            raise ValueError("Server name must be 1-48 letters, digits, '-' or '_'.")
        cfg = normalize_server_config(raw)
        stored = {k: v for k, v in cfg.items() if k != "type" and v not in ({}, [], None, False, "")}
        if cfg["type"] == "stdio":
            stored["args"] = cfg["args"]
        else:
            stored["type"] = cfg["type"]
        with self._lock:
            doc = self._raw_document()
            if previous_name and previous_name != name:
                if name in doc["mcpServers"]:
                    raise ValueError(f"A server named {name!r} already exists.")
                doc["mcpServers"].pop(previous_name, None)
                self._set_trusted(previous_name, None)
            doc["mcpServers"][name] = stored
            self._write_json(self.config_path, doc)
            if trust:
                self._set_trusted(name, launch_fingerprint(cfg))
        return cfg

    def delete(self, name: str) -> None:
        with self._lock:
            doc = self._raw_document()
            if name not in doc["mcpServers"]:
                raise KeyError(name)
            doc["mcpServers"].pop(name)
            self._write_json(self.config_path, doc)
            self._set_trusted(name, None)

    def update_fields(self, name: str, **fields: Any) -> dict[str, Any]:
        """Change non-launch fields (disabled/alwaysAllow) without touching trust."""
        with self._lock:
            doc = self._raw_document()
            raw = doc["mcpServers"].get(name)
            if not isinstance(raw, dict):
                raise KeyError(name)
            for key, value in fields.items():
                if value in (None, False, []):
                    raw.pop(key, None)
                else:
                    raw[key] = value
            self._write_json(self.config_path, doc)
        return self.get(name)

    def trust(self, name: str) -> None:
        with self._lock:
            self._set_trusted(name, launch_fingerprint(self.get(name)))
