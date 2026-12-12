"""Account and generation checks used by Studio's Key Vault."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re
from pathlib import Path
import sqlite3
from typing import Any

from doctor import provider_probe_request
from free_catalog import FREE_ROUTER, OPENROUTER, Model, account_id, parse_daily_quota, refresh_quota_after_request
from free_engine import request_for
from free_state import FreeState, retry_seconds
from openrouter_models import parse_free_model_ids

MODEL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9/._:-]{0,159}")
TEST_PROMPT = "Reply with OK."
DETAIL = {
    "accepted": "Provider accepted the key and returned its model catalog.",
    "reply_verified": "The selected free model returned a complete reply.",
    "invalid_key": "The provider rejected this API key.",
    "access_denied": "The account denied this request.",
    "no_balance": "No available account balance.",
    "rate_limited": "The provider reported a rate limit.",
    "quota_exhausted": "The free daily quota is exhausted.",
    "cooldown": "SmartCore Free is waiting before retrying this key.",
    "no_endpoint": "No free endpoint matched this request and account policy.",
    "no_models": "No matching models were returned.",
    "timeout": "The provider request timed out.",
    "unreachable": "Could not reach the provider.",
    "empty_reply": "The provider returned no complete text reply.",
    "media_only": "This provider is used for media in Studio.",
    "unsupported": "No diagnostic is available for this provider.",
    "upstream_error": "The provider request failed.",
}


def _model_name(value: Any, key: str) -> str | None:
    if isinstance(value, str) and MODEL_ID.fullmatch(value) and key not in value:
        return value
    return None


def _time_after(seconds: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=min(31_536_000, seconds))).isoformat()


def _finish(result: dict, reason: str, status: str = "warn", **fields) -> dict:
    return {**result, "status": status, "reason": reason, "detail": DETAIL[reason], **fields}


def _http_failure(result: dict, response, stage: str) -> dict:
    code = response.status_code
    retry_after = response.headers.get("Retry-After")
    retry_at = _time_after(retry_seconds(retry_after, default=0)) if retry_after else None
    reason = {
        401: "invalid_key", 402: "no_balance", 403: "access_denied", 429: "rate_limited",
    }.get(code, "upstream_error")
    if code == 404 and stage == "generation":
        reason = "no_endpoint"
    if code == 400 and stage == "credentials" and result["provider"] == "gemini":
        try:
            details = response.json().get("error", {}).get("details", [])
            if any(isinstance(d, dict) and d.get("reason") == "API_KEY_INVALID" for d in details):
                reason = "invalid_key"
        except (ValueError, TypeError, AttributeError):
            pass
    return _finish(result, reason, "fail" if reason in {"invalid_key", "access_denied"} else "warn",
                   http_status=code, retry_at=retry_at, stage=stage)


def _balances(document: dict) -> list[dict]:
    balances = []
    for row in document.get("balance_infos") or []:
        if not isinstance(row, dict) or row.get("currency") not in {"USD", "CNY"}:
            continue
        amount = row.get("total_balance")
        try:
            if isinstance(amount, str) and len(amount) <= 30 and Decimal(amount).is_finite():
                balances.append({"currency": row["currency"], "amount": amount})
        except InvalidOperation:
            continue
    return balances


def _catalog_ids(document: dict, provider: str, key: str) -> list[str]:
    if provider == "openrouter":
        names = parse_free_model_ids(document)[1:]
    elif provider == "gemini":
        names = [
            row["name"].removeprefix("models/") for row in document["models"]
            if isinstance(row, dict) and isinstance(row.get("name"), str)
            and "generateContent" in (row.get("supportedGenerationMethods") or [])
        ]
    else:
        names = [
            row.get("id") for row in document["data"] if isinstance(row, dict)
            and row.get("active", True) is not False
        ]
    return sorted({valid for name in names if (valid := _model_name(name, key))})


def inspect_key(provider: str, key: str, *, index: int, studio_models: list[str] | None,
                stats_db_path: Path | None = None, generate: bool = False) -> dict:
    """Use authenticated metadata, optionally followed by one price-capped request."""
    import httpx

    result: dict = {
        "name": f"provider:{provider}#{index}",
        "provider": provider, "checked_at": datetime.now(timezone.utc).isoformat(),
        "credential_verified": False, "stage": "credentials",
        "generation_verified": False, "models": [], "studio_models": [],
    }
    request = provider_probe_request(provider, key)
    if request is None:
        reason = "media_only" if provider == "fal" else "unsupported"
        return _finish(result, reason)

    headers = dict(request.header_items())
    stage = "credentials"
    try:
        with httpx.Client(headers=headers, timeout=6, follow_redirects=False, trust_env=False) as client:
            response = client.get(request.full_url, params={"pageSize": 1000} if provider == "gemini" else None)
            if response.status_code != 200:
                return _http_failure(result, response, stage)
            document = response.json()
            result["credential_verified"] = True
            stage = "catalog"
            if provider == "openrouter":
                quota = parse_daily_quota(document["data"])
                if quota is not None:
                    result["quota"] = quota
                response = client.get(f"{OPENROUTER}/models/user")
                if response.status_code != 200:
                    return _http_failure(result, response, stage)
                document = response.json()
                if not isinstance(document.get("data"), list):
                    return _finish(result, "upstream_error", stage=stage)

            models = _catalog_ids(document, provider, key)
            result["models"] = models[:200]
            result["model_count"] = len(models)
            result["studio_models"] = models[:200] if studio_models is None else sorted(set(models).intersection(studio_models))
            if provider == "deepseek":
                stage = "balance"
                response = client.get("https://api.deepseek.com/user/balance")
                if response.status_code != 200:
                    return _http_failure(result, response, stage)
                balance = response.json()
                result["balances"] = _balances(balance)
                if balance.get("is_available") is False:
                    return _finish(result, "no_balance", stage=stage)

            if provider == "openrouter":
                if result.get("quota", {}).get("remaining") == 0:
                    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
                    return _finish(result, "quota_exhausted", stage="quota", retry_at=tomorrow.isoformat())
                try:
                    cooldown = FreeState(stats_db_path).scores("chat")[1].get(account_id(key), 0)
                except (OSError, sqlite3.Error):
                    cooldown = 0
                if cooldown:
                    return _finish(result, "cooldown", stage="quota", retry_at=_time_after(cooldown))
                if generate:
                    stage = "generation"
                    return _test_reply(client, key, models[0] if models else FREE_ROUTER, result)
            return _finish(result, "accepted" if models else "no_models", "ok" if models else "warn", stage=stage)
    except httpx.TimeoutException:
        return _finish(result, "timeout", stage=stage)
    except httpx.TransportError:
        return _finish(result, "unreachable", stage=stage)
    except (ValueError, KeyError, TypeError, AttributeError):
        return _finish(result, "upstream_error", stage=stage)


def _test_reply(client, key: str, name: str, result: dict) -> dict:
    url, _, payload = request_for(Model("openrouter", name), key,
                                  [{"role": "user", "content": TEST_PROMPT}], 0.1)
    payload.update(stream=False, max_tokens=128)
    try:
        response = client.post(url, json=payload, timeout=30)
    finally:
        refresh_quota_after_request(key)
    if response.status_code != 200:
        return _http_failure(result, response, "generation")
    document = response.json()
    if document.get("error"):
        return _finish(result, "upstream_error", stage="generation")
    choices = document.get("choices") or []
    content = (choices[0].get("message") or {}).get("content") if choices else None
    if not isinstance(content, str) or not content.strip() or choices[0].get("finish_reason") != "stop":
        return _finish(result, "empty_reply", stage="generation")
    model = _model_name(document.get("model"), key) or name
    return _finish(result, "reply_verified", "ok", generation_verified=True, test_model=model, stage="generation")
