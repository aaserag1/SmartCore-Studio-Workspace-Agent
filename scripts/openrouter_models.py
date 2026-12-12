"""Discover zero-price text models under the current OpenRouter account policy."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from decimal import Decimal, InvalidOperation

FREE_ROUTER = "openrouter/free"
_FREE_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]*/[a-zA-Z0-9][a-zA-Z0-9._-]*:free")
_lock = threading.Lock()
_catalogs: dict[bytes, tuple[float, dict[str, frozenset[str]]]] = {}


def parse_free_model_ids(document: dict) -> tuple[str, ...]:
    ids: set[str] = set()
    rows = document.get("data")
    if not isinstance(rows, list):
        return (FREE_ROUTER,)
    for model in rows:
        if not isinstance(model, dict):
            continue
        model_id = model.get("id")
        if not isinstance(model_id, str) or not _FREE_ID.fullmatch(model_id):
            continue
        # This constrained decoder produces function calls only, even though its
        # output modality is listed as text. Studio expects textual answers.
        if model_id == "scaledown/toolcall:free":
            continue
        architecture = model.get("architecture")
        prices = model.get("pricing")
        if not isinstance(architecture, dict) or not isinstance(prices, dict):
            continue
        outputs = architecture.get("output_modalities")
        if not isinstance(outputs, list) or "text" not in outputs:
            continue
        endpoints = model.get("endpoints")
        if isinstance(endpoints, list) and "/api/v1/chat/completions" not in endpoints:
            continue
        try:
            if all(Decimal(str(prices[field])).is_zero() for field in ("prompt", "completion")) and all(
                Decimal(str(value)).is_zero() for value in prices.values()
            ):
                ids.add(model_id)
        except (KeyError, InvalidOperation, TypeError, ValueError):
            continue
    return (FREE_ROUTER, *sorted(ids))


def model_capabilities(document: dict) -> dict[str, frozenset[str]]:
    catalog = {FREE_ROUTER: frozenset({"vision", "tools"})}
    entries = document.get("data")
    if not isinstance(entries, list):
        return catalog
    allowed = set(parse_free_model_ids(document)) - {FREE_ROUTER}
    for row in entries:
        if not isinstance(row, dict) or str(row.get("id")) not in allowed:
            continue
        inputs = (row.get("architecture") or {}).get("input_modalities") or []
        params = row.get("supported_parameters") or []
        flags = {p for p in ("reasoning", "tools") if isinstance(params, list) and p in params}
        if isinstance(inputs, list) and "image" in inputs:
            flags.add("vision")
        catalog[row["id"]] = frozenset(flags)
    return catalog


def free_catalog(key: str = "") -> dict[str, frozenset[str]]:
    import httpx

    scope = hashlib.sha256(key.encode()).digest()
    with _lock:
        expires, catalog = _catalogs.get(scope, (0, {}))
        if time.monotonic() < expires:
            return catalog.copy()
        try:
            url = "https://openrouter.ai/api/v1/models" + ("/user" if key else "")
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            with httpx.stream("GET", url, headers=headers, timeout=5, trust_env=False, follow_redirects=False) as response:
                response.raise_for_status()
                raw = bytearray()
                for chunk in response.iter_bytes():
                    if len(raw) + len(chunk) > 4_000_000:
                        raise ValueError("OpenRouter catalog exceeds the size limit")
                    raw.extend(chunk)
            data = json.loads(raw)
            catalog = model_capabilities(data if isinstance(data, dict) else {})
            ttl = 300
        except (httpx.HTTPError, OSError, ValueError, TypeError, AttributeError):
            # Never substitute the unrestricted public list for an account.
            catalog = model_capabilities({})
            ttl = 30
        if len(_catalogs) >= 32:
            _catalogs.clear()
        _catalogs[scope] = (time.monotonic() + ttl, catalog)
        return catalog.copy()


def free_model_ids(key: str = "") -> tuple[str, ...]:
    return tuple(sorted(free_catalog(key), key=lambda name: (name != FREE_ROUTER, name)))
