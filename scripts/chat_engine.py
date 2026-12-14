#!/usr/bin/env python3
"""Chat persistence and multi-provider streaming engine for SmartCore Studio."""

from __future__ import annotations

import asyncio
from contextlib import aclosing
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
from typing import Any, AsyncIterator, Mapping

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agent_protocol import ChatInputMessage  # noqa: E402
from chat_store import (  # noqa: E402
    DEFAULT_CHAT_DB,
    PROJECT_ROOT,
    ChatStore,
    _CHAT_SCHEMA_SQL,
    get_chat_db_path,
)
from chat_targets import (  # noqa: E402
    GROQ_STUDIO_MODELS,
    PROVIDER_OPENAI_BASES,
    STUDIO_AUTO_MODEL,
    STUDIO_FREE_MODEL,
    STUDIO_PROVIDER_MODELS,
    ChatTarget,
    _provider_and_model,
    _studio_models,
    resolve_chat_targets,
    studio_model_catalog,
)
from check_config import (  # noqa: E402
    collect_environment_references,
    read_config,
    resolve_provider_keys,
)
from free_catalog import FREE_MODEL  # noqa: E402
from free_engine import stream_free  # noqa: E402
from local_inference import LOCAL_MODEL, LocalInference  # noqa: E402
from metrics_callback import SmartCoreMetricsLogger  # noqa: E402
from openrouter_models import FREE_ROUTER, free_model_ids  # noqa: E402

_STUDIO_HTTP_ERROR_MESSAGES: dict[int, str] = {
    401: "The provider rejected the API key.",
    402: "Insufficient account balance. Check provider credit.",
    403: "The key does not have access to this model.",
    404: "The model is unavailable for this account.",
    429: "Provider rate limit or quota reached.",
}
_SANITISED_PROVIDERS = frozenset({"deepseek", "groq", "openrouter"})

__all__ = [
    "SCRIPTS_DIR",
    "PROJECT_ROOT",
    "DEFAULT_CHAT_DB",
    "_CHAT_SCHEMA_SQL",
    "get_chat_db_path",
    "ChatStore",
    "PROVIDER_OPENAI_BASES",
    "STUDIO_AUTO_MODEL",
    "STUDIO_FREE_MODEL",
    "STUDIO_PROVIDER_MODELS",
    "GROQ_STUDIO_MODELS",
    "_studio_models",
    "studio_model_catalog",
    "ChatTarget",
    "_provider_and_model",
    "resolve_chat_targets",
    "stream_chat_completion",
    "ChatInputMessage",
    "read_config",
    "resolve_provider_keys",
    "collect_environment_references",
    "SmartCoreMetricsLogger",
    "FREE_MODEL",
    "stream_free",
    "LOCAL_MODEL",
    "LocalInference",
    "FREE_ROUTER",
    "free_model_ids",
]


def _build_attempt_list(
    targets: list[ChatTarget],
    *,
    requested_model: str,
    gateway_url: str | None,
    master_key: str,
    preferred_provider: str | None,
    preferred_key_index: int | None,
) -> list[dict[str, Any]]:
    """Build ordered gateway and direct provider attempt descriptors."""
    # Route through local LiteLLM gateway when running and no manual slot/provider override is active
    use_gateway = bool(
        gateway_url
        and master_key
        and not requested_model.startswith("studio/")
        and not preferred_provider
        and preferred_key_index is None
    )

    attempts: list[dict[str, Any]] = []
    if use_gateway and gateway_url:
        attempts.append(
            {
                "url": f"{gateway_url.rstrip('/')}/v1/chat/completions",
                "headers": {
                    "Authorization": f"Bearer {master_key}",
                    "Content-Type": "application/json",
                },
                "model": requested_model,
                "model_group": requested_model,
                "provider": "gateway",
                "key_label": "gateway",
                "is_fallback": False,
                "via_gateway": True,
            }
        )

    for target in targets:
        attempts.append(
            {
                "url": f"{target.api_base}/chat/completions",
                "headers": {
                    "Authorization": f"Bearer {target.api_key}",
                    "Content-Type": "application/json",
                },
                "model": target.upstream_model,
                "model_group": target.model_group,
                "provider": target.provider,
                "key_label": target.key_label,
                "is_fallback": target.is_fallback,
                "via_gateway": False,
            }
        )
    return attempts


def _no_attempts_error(requested_model: str, environ: Mapping[str, str]) -> dict[str, str]:
    """Return a structured error event when no target routes are configured."""
    unavailable = (
        requested_model.startswith("studio/openrouter/")
        and requested_model != STUDIO_FREE_MODEL
        and bool(resolve_provider_keys("OPENROUTER_API_KEY", environ))
    )
    return {
        "type": "error",
        "message": (
            "This free OpenRouter model is unavailable. Refresh the catalog or select OpenRouter Free Auto."
            if unavailable
            else "No configured API keys found for this model. Add a key in Key Vault first."
        ),
    }


def _build_request_payload(
    attempt_model: str,
    messages: list[ChatInputMessage],
    requested_model: str,
    temperature: float,
) -> dict[str, Any]:
    """Build the OpenAI-compatible streaming request JSON body."""
    payload: dict[str, Any] = {
        "model": attempt_model,
        "messages": messages,
        "temperature": temperature,
        "stream": True,
    }
    if requested_model.startswith("studio/openrouter/"):
        payload["provider"] = {"max_price": {"prompt": 0, "completion": 0, "request": 0}}
    return payload


def _sanitise_provider_error(
    status_code: Any, *, requested_model: str, provider: str
) -> str | None:
    """Return a safe generic message when provider error details must be masked."""
    if requested_model.startswith("studio/") or provider in _SANITISED_PROVIDERS:
        if isinstance(status_code, int) and not isinstance(status_code, bool):
            return _STUDIO_HTTP_ERROR_MESSAGES.get(
                status_code, "The provider rejected the request."
            )
        return "The provider rejected the request."
    return None


async def _extract_http_error(
    response: Any, *, requested_model: str, provider: str
) -> str:
    """Format a safe, bounded HTTP error snippet from an upstream response."""
    sanitised = _sanitise_provider_error(
        response.status_code, requested_model=requested_model, provider=provider
    )
    if sanitised is not None:
        return sanitised
    body = await response.aread()
    return body.decode("utf-8", errors="replace")[:180]


def _extract_sse_error(
    error_obj: Any, *, requested_model: str, provider: str
) -> str | None:
    """Format a safe, bounded error snippet from a mid-stream SSE error payload."""
    if isinstance(error_obj, dict):
        code = error_obj.get("code")
        msg = error_obj.get("message")
        raw_text = (
            msg.strip()
            if isinstance(msg, str) and msg.strip()
            else str(msg or error_obj)
        )
    elif isinstance(error_obj, str) and error_obj.strip():
        code = None
        raw_text = error_obj.strip()
    else:
        return None
    sanitised = _sanitise_provider_error(
        code, requested_model=requested_model, provider=provider
    )
    if sanitised is not None:
        return sanitised
    return raw_text[:180]


def _record_attempt_metric(
    logger: SmartCoreMetricsLogger,
    attempt: dict[str, Any],
    *,
    requested_model: str,
    started: datetime,
    finished: datetime,
    model_used: str | None = None,
    total_tokens: int = 0,
    attempted_fallbacks: int = 0,
    exception: Exception | None = None,
) -> None:
    """Record a non-gateway upstream attempt in the local telemetry logger."""
    if attempt["via_gateway"]:
        return
    resolved_model = model_used or attempt["model"]
    kwargs: dict[str, Any] = {
        "model": f"{attempt['provider']}/{resolved_model}",
        "litellm_params": {
            "litellm_metadata": {
                "model_group": attempt["model_group"],
                "original_model_group": requested_model,
                "attempted_fallbacks": attempted_fallbacks,
            }
        },
    }
    if exception is not None:
        kwargs["exception"] = exception
        logger.log_failure_event(kwargs, None, started, finished)
        return
    logger.log_success_event(
        kwargs,
        {"usage": {"total_tokens": total_tokens}, "model": resolved_model},
        started,
        finished,
    )


def _format_chat_error(errors: list[str]) -> dict[str, str]:
    """Build the final error event when all configured upstream attempts fail."""
    return {
        "type": "error",
        "message": "All configured providers failed: " + " | ".join(errors[:3]),
    }


async def _stream_single_attempt(
    client: Any,
    attempt: dict[str, Any],
    *,
    attempt_index: int,
    messages: list[ChatInputMessage],
    requested_model: str,
    temperature: float,
    logger: SmartCoreMetricsLogger,
    errors: list[str],
) -> AsyncIterator[dict[str, Any]]:
    """Execute one streaming attempt and yield meta/delta/replace/done events."""
    started = datetime.now(timezone.utc)
    t0 = time.perf_counter()
    payload = _build_request_payload(
        attempt["model"], messages, requested_model, temperature
    )
    full_text: list[str] = []
    total_tokens = 0
    actual_model = attempt["model"]
    sent_meta = False
    stream_error: str | None = None

    try:
        async with client.stream(
            "POST",
            attempt["url"],
            headers=attempt["headers"],
            json=payload,
        ) as response:
            if response.status_code >= 400:
                snippet = await _extract_http_error(
                    response,
                    requested_model=requested_model,
                    provider=attempt["provider"],
                )
                errors.append(
                    f"{attempt['key_label']} HTTP {response.status_code}: {snippet}"
                )
                _record_attempt_metric(
                    logger,
                    attempt,
                    requested_model=requested_model,
                    started=started,
                    finished=datetime.now(timezone.utc),
                    attempted_fallbacks=attempt_index,
                    exception=RuntimeError(f"HTTP {response.status_code}"),
                )
                return

            async for raw_line in response.aiter_lines():
                line = raw_line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                if not isinstance(chunk, dict):
                    continue

                err_msg = _extract_sse_error(
                    chunk.get("error"),
                    requested_model=requested_model,
                    provider=attempt["provider"],
                )
                if err_msg is not None:
                    stream_error = err_msg
                    errors.append(f"{attempt['key_label']}: {err_msg}")
                    if full_text:
                        full_text.clear()
                        yield {"type": "replace", "content": ""}
                    break

                if isinstance(chunk.get("model"), str) and chunk["model"]:
                    actual_model = chunk["model"]
                usage = chunk.get("usage")
                if isinstance(usage, dict):
                    raw_tokens = usage.get("total_tokens")
                    if raw_tokens is not None and not isinstance(raw_tokens, bool):
                        try:
                            total_tokens = int(raw_tokens) or total_tokens
                        except (TypeError, ValueError):
                            pass

                if not sent_meta:
                    sent_meta = True
                    yield {
                        "type": "meta",
                        "model_used": actual_model,
                        "provider": attempt["provider"],
                        "key_label": attempt["key_label"],
                        "is_fallback": attempt["is_fallback"],
                    }

                choices = chunk.get("choices")
                if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                    delta = choices[0].get("delta")
                    if isinstance(delta, dict):
                        piece = delta.get("content")
                        if isinstance(piece, str) and piece:
                            full_text.append(piece)
                            yield {"type": "delta", "content": piece}

        finished = datetime.now(timezone.utc)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        content = "".join(full_text)
        if not content:
            if stream_error is None:
                errors.append(f"{attempt['key_label']} returned empty stream.")
            _record_attempt_metric(
                logger,
                attempt,
                requested_model=requested_model,
                started=started,
                finished=finished,
                attempted_fallbacks=attempt_index,
                exception=RuntimeError(stream_error or "empty stream"),
            )
            return

        _record_attempt_metric(
            logger,
            attempt,
            requested_model=requested_model,
            started=started,
            finished=finished,
            model_used=actual_model,
            total_tokens=total_tokens,
            attempted_fallbacks=1 if attempt["is_fallback"] else 0,
        )
        yield {
            "type": "done",
            "content": content,
            "model_used": actual_model,
            "provider": attempt["provider"],
            "key_label": attempt["key_label"],
            "is_fallback": attempt["is_fallback"],
            "latency_ms": round(latency_ms, 1),
            "total_tokens": total_tokens,
        }
    except Exception as exc:
        errors.append(f"{attempt['key_label']}: {type(exc).__name__}")
        _record_attempt_metric(
            logger,
            attempt,
            requested_model=requested_model,
            started=started,
            finished=datetime.now(timezone.utc),
            attempted_fallbacks=attempt_index,
            exception=exc,
        )
        if full_text:
            full_text.clear()
            yield {"type": "replace", "content": ""}


async def stream_chat_completion(
    *,
    config_path: Path,
    environ: Mapping[str, str],
    messages: list[ChatInputMessage],
    requested_model: str,
    gateway_url: str | None = None,
    master_key: str = "",
    preferred_provider: str | None = None,
    preferred_key_index: int | None = None,
    temperature: float = 0.7,
    stats_logger: SmartCoreMetricsLogger | None = None,
    free_council: bool = False,
    local_runtime: LocalInference | None = None,
    free_public_providers: tuple[str, ...] = (),
) -> AsyncIterator[dict[str, Any]]:
    """Stream completion events across gateway or direct provider pool with fallback.

    Yields structured dicts:
      - {"type": "meta", "model_used": ..., "provider": ..., "key_label": ..., "is_fallback": ...}
      - {"type": "delta", "content": "..."}
      - {"type": "done", "content": "...", "model_used": ..., "provider": ..., "key_label": ..., "is_fallback": ..., "latency_ms": ..., "total_tokens": ...}
      - {"type": "error", "message": "..."}
    """
    # Reserved route, independent of presets, gateway overrides and paid fallback chains.
    if requested_model in (FREE_MODEL, LOCAL_MODEL):
        async with aclosing(
            stream_free(
                environ=environ,
                messages=messages,
                temperature=temperature,
                logger=stats_logger or SmartCoreMetricsLogger(),
                council=free_council,
                local_runtime=local_runtime,
                local_only=requested_model == LOCAL_MODEL,
                public_providers=free_public_providers,
            )
        ) as events:
            async for event in events:
                yield event
        return

    config = read_config(config_path)
    targets = await asyncio.to_thread(
        resolve_chat_targets,
        config,
        requested_model,
        environ,
        preferred_provider=preferred_provider,
        preferred_key_index=preferred_key_index,
    )
    attempts = _build_attempt_list(
        targets,
        requested_model=requested_model,
        gateway_url=gateway_url,
        master_key=master_key,
        preferred_provider=preferred_provider,
        preferred_key_index=preferred_key_index,
    )
    if not attempts:
        yield _no_attempts_error(requested_model, environ)
        return

    import httpx

    logger = stats_logger or SmartCoreMetricsLogger()
    errors: list[str] = []

    async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0)) as client:
        for idx, attempt in enumerate(attempts):
            completed = False
            async with aclosing(
                _stream_single_attempt(
                    client,
                    attempt,
                    attempt_index=idx,
                    messages=messages,
                    requested_model=requested_model,
                    temperature=temperature,
                    logger=logger,
                    errors=errors,
                )
            ) as events:
                async for event in events:
                    yield event
                    if event["type"] == "done":
                        completed = True
            if completed:
                return

    yield _format_chat_error(errors)
