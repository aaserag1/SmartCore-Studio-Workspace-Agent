#!/usr/bin/env python3
"""Validate a SmartCore/LiteLLM YAML configuration without contacting providers."""

from __future__ import annotations

import argparse
from copy import deepcopy
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping

try:
    import yaml
except ImportError as exc:  # pragma: no cover - exercised only on incomplete installs
    raise SystemExit(
        "PyYAML is required. Install requirements.txt or requirements-dev.txt first."
    ) from exc

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from env_utils import (  # noqa: E402
    DEFAULT_ENV_TEMPLATE as DEFAULT_ENV_TEMPLATE,
    ensure_env_file as ensure_env_file,
    find_litellm_executable as find_litellm_executable,
    generate_master_key as generate_master_key,
    load_env_file as load_env_file,
    mask_secret as mask_secret,
    parse_env_file as parse_env_file,
    resolve_listener_address as resolve_listener_address,
    resolve_provider_keys as resolve_provider_keys,
    split_key_values as split_key_values,
    update_env_variables as update_env_variables,
)

ENV_REFERENCE = re.compile(r"^os\.environ/([A-Za-z_][A-Za-z0-9_]*)$")
SENSITIVE_NAMES = {
    "api_key",
    "master_key",
    "api_token",
    "access_token",
    "secret",
    "password",
}
FALLBACK_FIELDS = ("fallbacks", "context_window_fallbacks")

__all__ = [
    "SCRIPTS_DIR",
    "ENV_REFERENCE",
    "SENSITIVE_NAMES",
    "FALLBACK_FIELDS",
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
    "collect_environment_references",
    "validate_config",
    "build_runtime_config",
    "extract_pinned_versions",
    "check_version_sync",
    "read_config",
    "build_parser",
    "main",
]


def _environment_reference(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    match = ENV_REFERENCE.fullmatch(value.strip())
    return match.group(1) if match else None


def _walk(value: Any, path: str = "config") -> Iterable[tuple[str, str, Any]]:
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}"
            yield child_path, str(key), child
            yield from _walk(child, child_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk(child, f"{path}[{index}]")


def collect_environment_references(config: Any) -> set[str]:
    references: set[str] = set()
    for _, _, value in _walk(config):
        reference = _environment_reference(value)
        if reference:
            references.add(reference)
    return references


def _validate_fallback_rules(
    rules: Any,
    field_name: str,
    model_names: set[str],
    errors: list[str],
) -> None:
    if not isinstance(rules, list):
        errors.append(f"router_settings.{field_name} must be a list.")
        return

    for index, fallback in enumerate(rules):
        label = f"router_settings.{field_name}[{index}]"
        if not isinstance(fallback, dict) or len(fallback) != 1:
            errors.append(f"{label} must map one model group to fallback groups.")
            continue
        source, targets = next(iter(fallback.items()))
        if source not in model_names:
            errors.append(f"{label} references unknown source model {source!r}.")
        if not isinstance(targets, list) or not targets:
            errors.append(f"{label} must contain at least one fallback model.")
            continue
        for target in targets:
            if target not in model_names:
                errors.append(f"{label} references unknown fallback model {target!r}.")
            if target == source:
                errors.append(f"{label} cannot fall back to itself.")


def _deployment_env_references(deployment: dict[str, Any]) -> set[str]:
    params = deployment.get("litellm_params")
    if not isinstance(params, dict):
        return set()
    return collect_environment_references(params)


def _is_deployment_configured(
    deployment: dict[str, Any], environ: Mapping[str, str]
) -> bool:
    refs = _deployment_env_references(deployment)
    return all(bool(resolve_provider_keys(ref, environ)) for ref in refs)


def validate_config(
    config: Any,
    *,
    check_environment: bool = False,
    allow_partial_providers: bool = False,
    environ: Mapping[str, str] | None = None,
) -> tuple[list[str], set[str]]:
    """Return validation errors and referenced environment-variable names."""
    env = os.environ if environ is None else environ
    errors: list[str] = []
    if not isinstance(config, dict):
        return ["The YAML root must be a mapping."], set()

    model_list = config.get("model_list")
    if not isinstance(model_list, list) or not model_list:
        errors.append("model_list must be a non-empty list.")
        model_list = []

    model_names: set[str] = set()
    deployment_refs: set[str] = set()
    for index, deployment in enumerate(model_list):
        label = f"model_list[{index}]"
        if not isinstance(deployment, dict):
            errors.append(f"{label} must be a mapping.")
            continue

        model_name = deployment.get("model_name")
        if not isinstance(model_name, str) or not model_name.strip():
            errors.append(f"{label}.model_name must be a non-empty string.")
        else:
            model_names.add(model_name)

        params = deployment.get("litellm_params")
        if not isinstance(params, dict):
            errors.append(f"{label}.litellm_params must be a mapping.")
            continue
        deployment_refs.update(collect_environment_references(params))
        provider_model = params.get("model")
        if not isinstance(provider_model, str) or "/" not in provider_model:
            errors.append(
                f"{label}.litellm_params.model must include a provider prefix."
            )

    for path, key, value in _walk(config):
        if key.lower() not in SENSITIVE_NAMES or value in (None, ""):
            continue
        if _environment_reference(value) is None:
            errors.append(
                f"{path} must reference an environment variable; "
                "do not store credentials in YAML."
            )

    general_settings = config.get("general_settings")
    master_key_var: str | None = None
    if not isinstance(general_settings, dict):
        errors.append("general_settings must be a mapping.")
    else:
        master_key_var = _environment_reference(general_settings.get("master_key"))
        if master_key_var is None:
            errors.append(
                "general_settings.master_key must use os.environ/LITELLM_MASTER_KEY."
            )

    router_settings = config.get("router_settings", {})
    if not isinstance(router_settings, dict):
        errors.append("router_settings must be a mapping.")
        router_settings = {}

    for field_name in FALLBACK_FIELDS:
        if field_name in router_settings:
            _validate_fallback_rules(
                router_settings.get(field_name, []), field_name, model_names, errors
            )

    references = collect_environment_references(config)
    if check_environment:
        if allow_partial_providers:
            active_deployments = [
                dep
                for dep in model_list
                if isinstance(dep, dict) and _is_deployment_configured(dep, env)
            ]
            if model_list and not active_deployments:
                errors.append(
                    "No provider deployments have populated credentials in the environment."
                )
            required_refs = sorted(
                ref for ref in references if ref not in deployment_refs
            )
        else:
            required_refs = sorted(references)

        for reference in required_refs:
            has_value = (
                bool(resolve_provider_keys(reference, env))
                if reference in deployment_refs
                else bool(env.get(reference, "").strip())
            )
            if not has_value:
                errors.append(f"Environment variable {reference} is missing or empty.")

        if master_key_var:
            master_key = env.get(master_key_var, "").strip()
            if master_key and not master_key.startswith("sk-"):
                errors.append(f"{master_key_var} must start with 'sk-'.")
            if master_key and len(master_key) < 24:
                errors.append(
                    f"{master_key_var} is too short; use at least 24 characters."
                )

    return errors, references


def _prune_fallback_rules(
    rules: Any, active_model_names: set[str]
) -> list[dict[str, list[str]]]:
    if not isinstance(rules, list):
        return []
    pruned: list[dict[str, list[str]]] = []
    for entry in rules:
        if not isinstance(entry, dict) or len(entry) != 1:
            continue
        source, targets = next(iter(entry.items()))
        if source not in active_model_names or not isinstance(targets, list):
            continue
        valid_targets = [
            target
            for target in targets
            if target in active_model_names and target != source
        ]
        if valid_targets:
            pruned.append({source: valid_targets})
    return pruned


def build_runtime_config(
    config: dict[str, Any],
    environ: Mapping[str, str] | None = None,
    *,
    allow_partial_providers: bool = False,
    enable_stats: bool = True,
    callback_path: str = "scripts.metrics_callback.smartcore_metrics",
) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    """Build an effective runtime LiteLLM config and child environment.

    Handles partial-provider pruning, fallback pruning, multi-key pool expansion
    (referencing temporary ``os.environ/SMARTCORE_POOL_*`` variables so raw keys
    are never written to YAML), and optional local stats callback registration.
    """
    env = os.environ if environ is None else environ
    runtime = deepcopy(config)
    extra_env: dict[str, str] = {}

    expanded_models: list[dict[str, Any]] = []
    skipped_deployments: list[str] = []
    key_counts: dict[str, int] = {}

    for deployment in runtime.get("model_list", []):
        if not isinstance(deployment, dict):
            continue
        model_name = str(deployment.get("model_name", ""))
        if allow_partial_providers and not _is_deployment_configured(deployment, env):
            skipped_deployments.append(model_name)
            continue

        params = deployment.get("litellm_params")
        api_key_ref = (
            _environment_reference(params.get("api_key"))
            if isinstance(params, dict)
            else None
        )
        if not api_key_ref:
            expanded_models.append(deployment)
            continue

        keys = resolve_provider_keys(api_key_ref, env)
        key_counts[api_key_ref] = len(keys)
        direct_singular = env.get(api_key_ref, "").strip()

        if len(keys) <= 1 and (not keys or direct_singular == keys[0]):
            expanded_models.append(deployment)
            continue

        for index, key_value in enumerate(keys, start=1):
            cloned = deepcopy(deployment)
            pool_var = f"SMARTCORE_POOL_{api_key_ref}_{index}"
            cloned["litellm_params"]["api_key"] = f"os.environ/{pool_var}"
            extra_env[pool_var] = key_value
            expanded_models.append(cloned)

    runtime["model_list"] = expanded_models
    active_model_names = {
        str(item["model_name"])
        for item in expanded_models
        if isinstance(item, dict) and item.get("model_name")
    }

    router_settings = runtime.get("router_settings")
    if isinstance(router_settings, dict):
        for field_name in FALLBACK_FIELDS:
            if field_name in router_settings:
                router_settings[field_name] = _prune_fallback_rules(
                    router_settings.get(field_name), active_model_names
                )

    if enable_stats:
        litellm_settings = runtime.setdefault("litellm_settings", {})
        if isinstance(litellm_settings, dict):
            callbacks = litellm_settings.get("callbacks")
            if not isinstance(callbacks, list):
                callbacks = []
            if callback_path not in callbacks:
                callbacks.append(callback_path)
            litellm_settings["callbacks"] = callbacks

    metadata = {
        "active_deployments": len(expanded_models),
        "active_models": sorted(active_model_names),
        "skipped_deployments": skipped_deployments,
        "key_counts": key_counts,
        "stats_enabled": enable_stats,
    }
    return runtime, extra_env, metadata


def extract_pinned_versions(
    project_root: Path,
) -> tuple[str | None, str | None]:
    """Read pinned LiteLLM versions from requirements.txt and docker-compose.yml."""
    req_path = project_root / "requirements.txt"
    compose_path = project_root / "docker-compose.yml"

    req_version: str | None = None
    if req_path.is_file():
        for raw_line in req_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            match = re.match(
                r"^litellm(?:\[[^\]]+\])?==([A-Za-z0-9.\-]+)$", line
            )
            if match:
                req_version = match.group(1)
                break

    compose_version: str | None = None
    if compose_path.is_file():
        compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
        if isinstance(compose, dict):
            services = compose.get("services", {})
            smartcore = services.get("smartcore", {}) if isinstance(services, dict) else {}
            image = smartcore.get("image", "") if isinstance(smartcore, dict) else ""
            if isinstance(image, str):
                match = re.search(r":v?([0-9]+\.[0-9]+\.[0-9A-Za-z.\-]+)$", image)
                if match:
                    compose_version = match.group(1)

    return req_version, compose_version


def check_version_sync(project_root: Path) -> list[str]:
    """Verify that requirements.txt and docker-compose.yml pin the same LiteLLM version."""
    req_version, compose_version = extract_pinned_versions(project_root)
    errors: list[str] = []
    if req_version is None:
        errors.append("Could not find pinned litellm version in requirements.txt.")
    if compose_version is None:
        errors.append("Could not find pinned litellm image tag in docker-compose.yml.")
    if req_version and compose_version and req_version != compose_version:
        errors.append(
            f"LiteLLM version mismatch: requirements.txt pins {req_version}, "
            f"docker-compose.yml pins {compose_version}."
        )
    return errors


def read_config(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"Configuration file not found: {path}") from exc
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML in {path}: {exc}") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", nargs="?", default="config.yaml", type=Path)
    parser.add_argument(
        "--env-file",
        type=Path,
        help="Load KEY=VALUE pairs before checking referenced variables.",
    )
    parser.add_argument(
        "--check-env",
        action="store_true",
        help="Require every referenced environment variable to be populated.",
    )
    parser.add_argument(
        "--allow-partial-providers",
        action="store_true",
        help="Allow starting when at least one provider deployment has credentials.",
    )
    parser.add_argument(
        "--check-versions",
        action="store_true",
        help="Verify that requirements.txt and docker-compose.yml pin the same LiteLLM version.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.env_file:
            load_env_file(args.env_file)
        config = read_config(args.config)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    errors, references = validate_config(
        config,
        check_environment=args.check_env,
        allow_partial_providers=args.allow_partial_providers,
    )
    if args.check_versions:
        project_root = Path(__file__).resolve().parent.parent
        errors.extend(check_version_sync(project_root))

    if errors:
        for error in errors:
            print(f"[ERROR] {error}", file=sys.stderr)
        return 1

    print(
        f"[OK] {args.config} is valid "
        f"({len(references)} environment variable references)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
