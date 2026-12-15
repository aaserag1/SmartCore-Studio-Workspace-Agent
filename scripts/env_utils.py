#!/usr/bin/env python3
"""Environment file parsing, secret masking, key pool resolution, and listener helpers."""

from __future__ import annotations

import os
from pathlib import Path
import re
import secrets
import shutil
import sysconfig
from typing import Any, Mapping

DEFAULT_ENV_TEMPLATE = (
    "# Provider credentials (required for default config)\n"
    "GEMINI_API_KEY=\n"
    "DEEPSEEK_API_KEY=\n\n"
    "# Optional multi-key load balancing pools (comma-separated)\n"
    "# GEMINI_API_KEYS=key1,key2\n"
    "# DEEPSEEK_API_KEYS=key1,key2\n\n"
    "# Gateway authentication\n"
    "LITELLM_MASTER_KEY=\n\n"
    "# Local listener settings used by scripts/start_proxy.py\n"
    "HOST=127.0.0.1\n"
    "PORT=4000\n"
)

__all__ = [
    "DEFAULT_ENV_TEMPLATE",
    "parse_env_file",
    "load_env_file",
    "generate_master_key",
    "ensure_env_file",
    "update_env_variables",
    "split_key_values",
    "resolve_provider_keys",
    "mask_secret",
    "find_litellm_executable",
    "resolve_listener_address",
]


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse the small KEY=VALUE subset used by this project."""
    values: dict[str, str] = {}
    if not path.exists():
        return values

    for line_number, raw_line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise ValueError(f"{path}:{line_number}: expected KEY=VALUE")

        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError(f"{path}:{line_number}: invalid variable name {name!r}")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[name] = value

    return values


def load_env_file(path: Path) -> dict[str, str]:
    """Load values without replacing variables already present in the process."""
    values = parse_env_file(path)
    for name, value in values.items():
        os.environ.setdefault(name, value)
    return values


def generate_master_key() -> str:
    """Generate a gateway master key formatted for LiteLLM proxy clients."""
    return "sk-" + secrets.token_urlsafe(32)


def ensure_env_file(
    env_path: Path,
    example_path: Path | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Create or update a local .env file and ensure LITELLM_MASTER_KEY is populated."""
    existed = env_path.exists()
    if existed and not force:
        existing_values = parse_env_file(env_path)
        lines = env_path.read_text(encoding="utf-8").splitlines()
    else:
        existing_values = {}
        if example_path and example_path.is_file():
            lines = example_path.read_text(encoding="utf-8").splitlines()
        else:
            lines = DEFAULT_ENV_TEMPLATE.splitlines()

    generated_master_key = False
    current_master = existing_values.get("LITELLM_MASTER_KEY", "").strip()
    if force or not current_master:
        new_master_key = generate_master_key()
        generated_master_key = True
        updated_lines: list[str] = []
        replaced = False
        for line in lines:
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                raw_name = stripped[7:].lstrip() if stripped.startswith("export ") else stripped
                key_name = raw_name.split("=", 1)[0].strip()
                if key_name == "LITELLM_MASTER_KEY":
                    updated_lines.append(f"LITELLM_MASTER_KEY={new_master_key}")
                    replaced = True
                    continue
            updated_lines.append(line)
        if not replaced:
            if updated_lines and updated_lines[-1] != "":
                updated_lines.append("")
            updated_lines.append(f"LITELLM_MASTER_KEY={new_master_key}")
        lines = updated_lines

    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "path": env_path,
        "created": not existed or force,
        "generated_master_key": generated_master_key,
        "values": parse_env_file(env_path),
    }


def update_env_variables(
    env_path: Path,
    updates: Mapping[str, str | None],
    example_path: Path | None = None,
) -> dict[str, str]:
    """Update or remove KEY=VALUE entries in a .env file while preserving comments."""
    if env_path.is_file():
        lines = env_path.read_text(encoding="utf-8").splitlines()
    elif example_path and example_path.is_file():
        lines = example_path.read_text(encoding="utf-8").splitlines()
    else:
        lines = DEFAULT_ENV_TEMPLATE.splitlines()

    remaining = {}
    for key_name, new_val in updates.items():
        if new_val is not None and any(ch in new_val for ch in ("\r", "\n")):
            raise ValueError(f"Invalid newline character in environment value for {key_name!r}.")
        remaining[key_name] = new_val
    new_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            is_export = stripped.startswith("export ")
            raw_pair = stripped[7:].lstrip() if is_export else stripped
            key_name = raw_pair.split("=", 1)[0].strip()
            if key_name in remaining:
                new_val = remaining.pop(key_name)
                if new_val is not None:
                    prefix = "export " if is_export else ""
                    new_lines.append(f"{prefix}{key_name}={new_val}")
                continue
        new_lines.append(line)

    for key_name, new_val in remaining.items():
        if new_val is None:
            continue
        if new_lines and new_lines[-1] != "":
            new_lines.append("")
        new_lines.append(f"{key_name}={new_val}")

    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return parse_env_file(env_path)


def split_key_values(raw: str) -> list[str]:
    """Split single or comma/newline/semicolon-delimited API keys."""
    keys: list[str] = []
    for chunk in re.split(r"[,;\r\n]+", raw):
        cleaned = chunk.strip()
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {"'", '"'}:
            cleaned = cleaned[1:-1].strip()
        if cleaned:
            keys.append(cleaned)
    return keys


def resolve_provider_keys(
    env_var: str, environ: Mapping[str, str] | None = None
) -> list[str]:
    """Resolve one or more unique API keys for an environment variable reference.

    Checks ``VAR`` (supporting comma-separated keys), ``VARS`` (plural pool),
    and numbered variables ``VAR_1``, ``VAR_2``, ... in numeric order.
    """
    env = os.environ if environ is None else environ
    collected: list[str] = []
    seen: set[str] = set()

    def _add(raw_value: str | None) -> None:
        if not raw_value:
            return
        for key in split_key_values(raw_value):
            if key not in seen:
                seen.add(key)
                collected.append(key)

    _add(env.get(env_var))
    if not env_var.endswith("S"):
        _add(env.get(f"{env_var}S"))

    numbered_pattern = re.compile(rf"^{re.escape(env_var)}_(\d+)$")
    numbered_matches: list[tuple[int, str]] = []
    for candidate in env:
        match = numbered_pattern.match(candidate)
        if match:
            numbered_matches.append((int(match.group(1)), candidate))
    for _, key_name in sorted(numbered_matches, key=lambda item: item[0]):
        _add(env.get(key_name))

    return collected


def mask_secret(secret: str) -> str:
    """Return a non-sensitive preview of a secret for diagnostics."""
    if len(secret) <= 8:
        return "*" * len(secret)
    return f"{secret[:4]}...{secret[-4:]}"


def find_litellm_executable() -> str | None:
    """Find the LiteLLM console script from PATH or this Python environment."""
    from_path = shutil.which("litellm")
    if from_path:
        return from_path

    scripts_directory = Path(sysconfig.get_path("scripts"))
    for candidate in (
        scripts_directory / "litellm.exe",
        scripts_directory / "litellm",
    ):
        if candidate.is_file():
            return str(candidate)
    return None


def resolve_listener_address(
    host_arg: str | None = None,
    port_arg: int | None = None,
    environ: Mapping[str, str] | None = None,
) -> tuple[str, int]:
    """Resolve listener host and port safely from CLI flags and environment."""
    env = os.environ if environ is None else environ
    host = (host_arg if host_arg is not None else env.get("HOST", "")).strip() or "127.0.0.1"

    if port_arg is not None:
        port = port_arg
    else:
        raw_port = env.get("PORT", "").strip()
        if not raw_port:
            port = 4000
        else:
            try:
                port = int(raw_port)
            except ValueError as exc:
                raise ValueError(f"Invalid PORT value {raw_port!r}.") from exc

    if not (1 <= port <= 65535):
        raise ValueError("Port must be between 1 and 65535.")
    return host, port
