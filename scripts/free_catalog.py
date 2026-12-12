"""Free Engine inventory. Only fixed endpoints and installed local weights are eligible."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
import threading
import time
from typing import Mapping

from agent_protocol import TOOL_JSON_FORMAT_RULE, message_text
from check_config import resolve_provider_keys
from openrouter_models import FREE_ROUTER, free_catalog

FREE_MODEL = "smartcore-free"
OPENROUTER = "https://openrouter.ai/api/v1"
OLLAMA = "http://127.0.0.1:11434"
_lock = threading.Lock()
_quota_cache: dict[str, tuple[float, dict | None]] = {}


@dataclass(frozen=True)
class Model:
    provider: str
    name: str
    features: frozenset[str] = frozenset()

    @property
    def id(self) -> str:
        return f"{self.provider}/{self.name}"


def key_for(environ: Mapping[str, str]) -> str:
    keys = resolve_provider_keys("OPENROUTER_API_KEY", environ)
    return keys[0] if keys else ""


def account_id(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:24]


def parse_daily_quota(data: dict) -> dict | None:
    counts = data.get("free_model_daily_requests")
    if not isinstance(counts, dict):
        return None
    fields = {k: counts.get(k) for k in ("limit", "remaining", "used")}
    if all(type(v) is int and v >= 0 for v in fields.values()) and fields["remaining"] <= fields["limit"]:
        return fields
    return None


def daily_quota(key: str) -> dict | None:
    """Cache only documented daily request counters, never the key or billing data."""
    import httpx

    account = account_id(key)
    with _lock:
        expires, value = _quota_cache.get(account, (0, None))
        if time.monotonic() < expires:
            return value
        value = None
        try:
            response = httpx.get(
                f"{OPENROUTER}/key", headers={"Authorization": f"Bearer {key}"},
                timeout=3, trust_env=False, follow_redirects=False,
            )
            value = parse_daily_quota(response.raise_for_status().json()["data"])
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            pass
        if len(_quota_cache) >= 32:
            _quota_cache.clear()
        _quota_cache[account] = (time.monotonic() + 60, value)
        return value


def refresh_quota_after_request(key: str) -> None:
    with _lock:
        _quota_cache.pop(account_id(key), None)


def local_models() -> list[Model]:
    """Require locally installed GGUF weights and a chat capability. Never pull a model."""
    import httpx

    result = []
    try:
        with httpx.Client(base_url=OLLAMA, timeout=1.2, trust_env=False, follow_redirects=False) as client:
            tags = client.get("/api/tags").raise_for_status().json().get("models")
            if not isinstance(tags, list):
                return []
            for tag in tags[:32]:
                if not isinstance(tag, dict):
                    continue
                name = tag.get("name")
                if not isinstance(name, str) or not re.fullmatch(r"[\w][\w./:-]{0,160}", name):
                    continue
                if "cloud" in name.lower() or tag.get("remote_host") or tag.get("remote_model"):
                    continue
                if (tag.get("details") or {}).get("format") != "gguf" or int(tag.get("size", 0)) <= 0:
                    continue
                try:
                    info = client.post("/api/show", json={"model": name}).raise_for_status().json()
                    caps = info.get("capabilities")
                    if info.get("remote_host") or info.get("remote_model") or not isinstance(caps, list):
                        continue
                    if "completion" in caps:
                        flags = {c for c in ("tools", "vision") if c in caps}
                        if "thinking" in caps:
                            flags.add("reasoning")
                        result.append(Model("ollama", name, frozenset(flags)))
                except (httpx.HTTPError, ValueError, TypeError, AttributeError):
                    continue
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        pass
    return result


def inventory(key: str) -> tuple[list[Model], dict | None]:
    models = []
    quota = None
    if key:
        models.extend(Model("openrouter", name, flags) for name, flags in free_catalog(key).items())
        quota = daily_quota(key)
    return models + local_models(), quota


def classify(messages: list[dict]) -> str:
    text = ""
    tools = False
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, list):
            if any(isinstance(item, dict) and item.get("type") == "image_url" for item in content):
                return "vision"
        if msg.get("role") == "system" and TOOL_JSON_FORMAT_RULE in message_text(content):
            tools = True
        if msg.get("role") == "user":
            text = message_text(content).lower()
    if tools:
        return "tools"
    if re.search(r"\x60{3}|\b(code|debug|python|typescript|javascript|sql|refactor|function|class)\b|برمج|كود|بايثون|دالة", text):
        return "code"
    if re.search(r"\b(prove|reason|analyse|analyze|math|compare)\b|قارن|حلل|تحليل|برهن|معادلة", text):
        return "reasoning"
    return "arabic" if re.search("[\u0600-\u06ff]", text) else "chat"


def priority(model: Model, task: str, learned: float) -> float:
    name = model.name.lower()
    if name == FREE_ROUTER:
        return -100
    score = learned
    if task in model.features:
        score += 4
    if task == "code" and re.search("coder|code|devstral", name):
        score += 5
    if task == "arabic" and re.search("arabic|jais|allam|multilingual", name):
        score += 3
    if task == "chat" and re.search("mini|small|flash|lite", name):
        score += 1
    return score
