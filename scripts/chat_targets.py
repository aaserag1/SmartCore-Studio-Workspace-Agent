#!/usr/bin/env python3
"""Provider target resolution and Studio model catalog helpers."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import sys
from typing import Any, Callable, Iterator, Mapping

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from check_config import collect_environment_references, resolve_provider_keys  # noqa: E402
import openrouter_models  # noqa: E402
from openrouter_models import FREE_ROUTER, free_model_ids  # noqa: E402

_ORIGIN_FREE_MODEL_IDS = openrouter_models.free_model_ids

PROVIDER_OPENAI_BASES: dict[str, str] = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "deepseek": "https://api.deepseek.com",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "openai": "https://api.openai.com/v1",
}

STUDIO_AUTO_MODEL = "studio/auto"
STUDIO_FREE_MODEL = "studio/openrouter/openrouter/free"
STUDIO_PROVIDER_MODELS = (
    ("gemini", "gemini-3.1-flash-lite", "GEMINI_API_KEY"),
    ("deepseek", "deepseek-flash", "DEEPSEEK_API_KEY"),
    ("gemini", "gemini-3.5-flash", "GEMINI_API_KEY"),
    ("deepseek", "deepseek-v4-pro", "DEEPSEEK_API_KEY"),
)
GROQ_STUDIO_MODELS = (
    ("groq", "qwen/qwen3.8-27b", "GROQ_API_KEY"),
    ("groq", "openai/gpt-oss-20b", "GROQ_API_KEY"),
    ("groq", "openai/gpt-oss-120b", "GROQ_API_KEY"),
)

_DEEPSEEK_STUDIO_ALIASES = {
    "studio/deepseek/deepseek-chat": "studio/deepseek/deepseek-flash",
    "studio/deepseek/deepseek-reasoner": "studio/deepseek/deepseek-v4-pro",
}
_DEEPSEEK_CONFIG_ALIASES = {
    "deepseek-chat": "deepseek-flash",
    "deepseek-reasoner": "deepseek-v4-pro",
}

__all__ = [
    "PROVIDER_OPENAI_BASES",
    "STUDIO_AUTO_MODEL",
    "STUDIO_FREE_MODEL",
    "STUDIO_PROVIDER_MODELS",
    "GROQ_STUDIO_MODELS",
    "ChatTarget",
    "_provider_and_model",
    "_studio_models",
    "studio_model_catalog",
    "resolve_chat_targets",
]


def _resolve_free_model_ids_fn(
    free_model_ids_fn: Callable[[str], tuple[str, ...]] | None = None,
) -> Callable[[str], tuple[str, ...]]:
    """Resolve the OpenRouter free-model discovery function, honoring test patches."""
    if free_model_ids_fn is not None:
        return free_model_ids_fn
    for module_name in ("chat_engine", "scripts.chat_engine"):
        mod = sys.modules.get(module_name)
        candidate = getattr(mod, "free_model_ids", None) if mod is not None else None
        if callable(candidate) and candidate is not _ORIGIN_FREE_MODEL_IDS:
            return candidate
    if free_model_ids is not _ORIGIN_FREE_MODEL_IDS:
        return free_model_ids
    return openrouter_models.free_model_ids


def _studio_models(
    environ: Mapping[str, str],
    *,
    include_openrouter: bool = True,
    free_model_ids_fn: Callable[[str], tuple[str, ...]] | None = None,
) -> Iterator[tuple[str, str, str]]:
    """Yield `(provider, model, env_var)` tuples for Studio direct models."""
    yield from STUDIO_PROVIDER_MODELS
    yield from GROQ_STUDIO_MODELS
    keys = resolve_provider_keys("OPENROUTER_API_KEY", environ) if include_openrouter else []
    if keys:
        lookup_free_models = _resolve_free_model_ids_fn(free_model_ids_fn)
        for model in lookup_free_models(keys[0]):
            yield "openrouter", model, "OPENROUTER_API_KEY"


def studio_model_catalog(
    environ: Mapping[str, str],
    *,
    provider_filter: str | None = None,
    free_model_ids_fn: Callable[[str], tuple[str, ...]] | None = None,
) -> list[dict[str, str]]:
    """Return available `studio/...` model catalog entries for configured keys."""
    return [
        {
            "id": f"studio/{provider}/{model}",
            "provider": provider,
            "model": model,
            "access": "free" if provider == "openrouter" else "account",
        }
        for provider, model, env_var in _studio_models(
            environ,
            include_openrouter=provider_filter in (None, "openrouter"),
            free_model_ids_fn=free_model_ids_fn,
        )
        if (provider_filter is None or provider == provider_filter)
        and resolve_provider_keys(env_var, environ)
    ]


@dataclass(frozen=True)
class ChatTarget:
    """Resolved upstream model & credential candidate."""

    model_group: str
    provider: str
    upstream_model: str
    api_base: str
    api_key: str
    key_label: str
    is_fallback: bool


def _provider_and_model(litellm_model: str) -> tuple[str, str]:
    """Split a `provider/model` string into lowercase provider and upstream model."""
    if "/" in litellm_model:
        provider, upstream = litellm_model.split("/", 1)
        return provider.strip().lower(), upstream.strip()
    return "openai", litellm_model.strip()


def _order_key_slots(
    keys: list[str],
    *,
    preferred_key_index: int | None,
    allow_override: bool,
) -> list[tuple[int, str]]:
    """Return 1-indexed `(slot, key)` pairs, promoting `preferred_key_index` if allowed."""
    slots = list(enumerate(keys, start=1))
    if (
        allow_override
        and preferred_key_index is not None
        and 1 <= preferred_key_index <= len(slots)
    ):
        slots.insert(0, slots.pop(preferred_key_index - 1))
    return slots


def _resolve_studio_targets(
    requested_model: str,
    environ: Mapping[str, str],
    *,
    preferred_provider: str | None,
    preferred_key_index: int | None,
    free_model_ids_fn: Callable[[str], tuple[str, ...]] | None,
) -> list[ChatTarget]:
    """Resolve direct `studio/...` model requests across configured provider key pools."""
    targets: list[ChatTarget] = []
    if requested_model == STUDIO_FREE_MODEL:
        models: tuple[tuple[str, str, str], ...] = (
            ("openrouter", FREE_ROUTER, "OPENROUTER_API_KEY"),
        )
    elif requested_model.startswith("studio/openrouter/"):
        models = tuple(
            entry
            for entry in _studio_models(environ, free_model_ids_fn=free_model_ids_fn)
            if entry[0] == "openrouter"
        )
    else:
        models = STUDIO_PROVIDER_MODELS + (
            () if requested_model == STUDIO_AUTO_MODEL else GROQ_STUDIO_MODELS
        )

    for provider, model, env_var in models:
        model_id = f"studio/{provider}/{model}"
        if requested_model not in (model_id, STUDIO_AUTO_MODEL):
            continue
        keys = resolve_provider_keys(env_var, environ)
        if not keys:
            continue
        slots = _order_key_slots(
            keys,
            preferred_key_index=preferred_key_index,
            allow_override=(preferred_provider == provider),
        )
        is_fallback = bool(targets)
        targets.extend(
            ChatTarget(
                model_id,
                provider,
                model,
                PROVIDER_OPENAI_BASES[provider],
                key,
                f"{provider}#{slot}",
                is_fallback,
            )
            for slot, key in slots
        )
    return targets


def _build_fallback_chain(
    config: dict[str, Any], requested_model: str
) -> list[tuple[str, bool]]:
    """Build ordered `(group_name, is_fallback)` pairs from router_settings."""
    fallback_chain: list[tuple[str, bool]] = [(requested_model, False)]
    if not isinstance(config, dict):
        return fallback_chain
    seen_groups = {requested_model}
    router_settings = config.get("router_settings", {})
    if not isinstance(router_settings, dict):
        return fallback_chain
    fallbacks = router_settings.get("fallbacks")
    if not isinstance(fallbacks, (list, tuple)):
        return fallback_chain
    for entry in fallbacks:
        if isinstance(entry, dict) and requested_model in entry:
            targets_val = entry.get(requested_model)
            if not isinstance(targets_val, (list, tuple)):
                continue
            for target_group in targets_val:
                if not isinstance(target_group, str):
                    continue
                group_str = target_group.strip()
                if group_str and group_str not in seen_groups:
                    seen_groups.add(group_str)
                    fallback_chain.append((group_str, True))
    return fallback_chain


def _prioritize_provider_targets(
    targets: list[ChatTarget], preferred_provider: str | None
) -> list[ChatTarget]:
    """Promote targets matching `preferred_provider` ahead of remaining fallbacks."""
    if not preferred_provider:
        return targets
    matching = [t for t in targets if t.provider == preferred_provider]
    if not matching:
        return targets
    others = [t for t in targets if t.provider != preferred_provider]
    return [
        replace(t, is_fallback=False if idx == 0 else t.is_fallback)
        for idx, t in enumerate(matching)
    ] + [replace(t, is_fallback=True) for t in others]


def _resolve_config_targets(
    config: dict[str, Any],
    requested_model: str,
    environ: Mapping[str, str],
    *,
    preferred_provider: str | None,
    preferred_key_index: int | None,
) -> list[ChatTarget]:
    """Resolve LiteLLM config deployments and fallback groups into ordered targets."""
    if not isinstance(config, dict):
        return []
    model_list = config.get("model_list")
    if not isinstance(model_list, (list, tuple)):
        return []
    model_groups: dict[str, list[dict[str, Any]]] = {}
    for dep in model_list:
        if not isinstance(dep, dict):
            continue
        raw_name = dep.get("model_name")
        if not isinstance(raw_name, str):
            continue
        name = raw_name.strip()
        if name:
            model_groups.setdefault(name, []).append(dep)

    targets: list[ChatTarget] = []
    for group_name, is_fallback in _build_fallback_chain(config, requested_model):
        for dep in model_groups.get(group_name, []):
            params = dep.get("litellm_params")
            if not isinstance(params, dict):
                continue
            raw_model = params.get("model")
            if not isinstance(raw_model, str) or not raw_model.strip():
                continue
            provider, upstream_model = _provider_and_model(raw_model)
            if not provider or not upstream_model:
                continue
            raw_base = params.get("api_base")
            api_base = (
                str(raw_base).strip()
                if isinstance(raw_base, str)
                else PROVIDER_OPENAI_BASES.get(provider, "")
            ).rstrip("/")
            if not api_base:
                continue
            if (
                provider == "deepseek"
                and api_base == PROVIDER_OPENAI_BASES["deepseek"]
            ):
                upstream_model = _DEEPSEEK_CONFIG_ALIASES.get(
                    upstream_model, upstream_model
                )

            refs = sorted(
                collect_environment_references({"api_key": params.get("api_key")})
            )
            if not refs:
                continue
            keys = resolve_provider_keys(refs[0], environ)
            if not keys:
                continue

            indexed = _order_key_slots(
                keys,
                preferred_key_index=preferred_key_index,
                allow_override=(
                    preferred_provider is None or preferred_provider == provider
                ),
            )
            for slot, key_val in indexed:
                targets.append(
                    ChatTarget(
                        model_group=group_name,
                        provider=provider,
                        upstream_model=upstream_model,
                        api_base=api_base,
                        api_key=key_val,
                        key_label=f"{provider}#{slot}",
                        is_fallback=is_fallback,
                    )
                )

    return _prioritize_provider_targets(targets, preferred_provider)


def resolve_chat_targets(
    config: dict[str, Any],
    requested_model: str,
    environ: Mapping[str, str],
    *,
    preferred_provider: str | None = None,
    preferred_key_index: int | None = None,
    free_model_ids_fn: Callable[[str], tuple[str, ...]] | None = None,
) -> list[ChatTarget]:
    """Build ordered primary + fallback targets for a chat request."""
    if not isinstance(requested_model, str) or not requested_model.strip():
        return []
    requested_model = _DEEPSEEK_STUDIO_ALIASES.get(requested_model, requested_model)
    if requested_model.startswith("studio/"):
        return _resolve_studio_targets(
            requested_model,
            environ,
            preferred_provider=preferred_provider,
            preferred_key_index=preferred_key_index,
            free_model_ids_fn=free_model_ids_fn,
        )
    return _resolve_config_targets(
        config,
        requested_model,
        environ,
        preferred_provider=preferred_provider,
        preferred_key_index=preferred_key_index,
    )
