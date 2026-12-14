#!/usr/bin/env python3
"""Local Web Chat Bridge (Extension WebSocket + Persistent Playwright + Outbound Webhooks)."""

from __future__ import annotations

import asyncio
from contextlib import aclosing, suppress
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import hmac
import json
import math
from pathlib import Path
import sys
import time
from typing import Any, AsyncIterator
from urllib.parse import urlparse, urlunparse
import uuid

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agent_protocol import ChatInputMessage  # noqa: E402
from browser_agent import BrowserSessionManager  # noqa: E402
from bridge_adapters import (  # noqa: E402
    DEFAULT_WEB_ADAPTERS as DEFAULT_WEB_ADAPTERS,
    detect_human_gate,
    detect_site_adapter_id,
)
from bridge_config import BridgeConfigStore, PROJECT_ROOT, get_bridge_config_path, get_extension_dir  # noqa: E402
from bridge_prompt import format_messages_for_web_chat, latest_bridge_attachment  # noqa: E402


_ALLOWED_PROBE_GROUPS = ("input", "send", "response", "stop", "error")
_ALLOWED_PROBE_METRICS = ("total", "visible", "enabled", "matched")
_MAX_DIAGNOSTIC_ELAPSED_MS = 86_400_000
_MAX_DIAGNOSTIC_PROBE_COUNT = 1_000_000


def _bounded_int(val: Any, *, maximum: int) -> int | None:
    """Coerce a finite numeric/digit value to ``[0, maximum]``, rejecting bool/NaN/Inf."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, int):
        if val <= 0:
            return 0
        return maximum if val >= maximum else val
    if isinstance(val, float):
        if not math.isfinite(val):
            return None
        if val <= 0:
            return 0
        return maximum if val >= maximum else int(val)
    if isinstance(val, str):
        text = val.strip()
        if not text or len(text) > 64:
            return None
        try:
            parsed = float(text)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(parsed):
            return None
        if parsed <= 0:
            return 0
        return maximum if parsed >= maximum else int(parsed)
    return None


def _sanitize_diagnostic_url(raw_url: Any) -> str | None:
    """Strip credentials, query string, and fragment from diagnostic URLs."""
    if not isinstance(raw_url, str):
        return None
    text = raw_url.strip()
    if not text:
        return None
    try:
        parsed = urlparse(text)
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme == "about":
        path = parsed.path.strip()
        return f"about:{path}"[:300] if path else None
    if scheme not in ("http", "https"):
        return None
    host_port = parsed.netloc.rsplit("@", 1)[-1]
    if not host_port:
        return None
    return urlunparse((scheme, host_port, parsed.path, "", "", ""))[:300]


def _sanitize_diagnostics(raw: Any) -> dict[str, Any] | None:
    """Validate and bound diagnostic metadata attached to extension errors."""
    if not isinstance(raw, dict) or not raw:
        return None
    clean: dict[str, Any] = {}
    for key in ("stage", "adapter_id", "submit_mode", "reject_reason"):
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            clean[key] = val.strip()[:300]
    clean_url = _sanitize_diagnostic_url(raw.get("url"))
    if clean_url:
        clean["url"] = clean_url
    for key in ("saw_generating", "saw_reply_node", "confirmed_submission"):
        val = raw.get(key)
        if isinstance(val, bool):
            clean[key] = val
    elapsed = _bounded_int(raw.get("elapsed_ms"), maximum=_MAX_DIAGNOSTIC_ELAPSED_MS)
    if elapsed is not None:
        clean["elapsed_ms"] = elapsed
    raw_probes = raw.get("probes")
    if isinstance(raw_probes, dict) and raw_probes:
        probes: dict[str, dict[str, int]] = {}
        for group, counts in raw_probes.items():
            if not isinstance(group, str) or group not in _ALLOWED_PROBE_GROUPS or not isinstance(counts, dict):
                continue
            entry: dict[str, int] = {}
            for metric in _ALLOWED_PROBE_METRICS:
                bounded = _bounded_int(counts.get(metric), maximum=_MAX_DIAGNOSTIC_PROBE_COUNT)
                if bounded is not None:
                    entry[metric] = bounded
            if entry:
                probes[group] = entry
        if probes:
            clean["probes"] = probes
    return clean or None


def _format_diagnostics_summary(diag: dict[str, Any]) -> str:
    """Render a compact single-line diagnostic tag from sanitized failure metadata."""
    parts: list[str] = []
    for label, key in (
        ("stage", "stage"),
        ("adapter", "adapter_id"),
        ("reason", "reject_reason"),
        ("submit", "submit_mode"),
    ):
        if diag.get(key):
            parts.append(f"{label}={diag[key]}")
    for label, key in (
        ("gen", "saw_generating"),
        ("reply", "saw_reply_node"),
        ("confirmed", "confirmed_submission"),
    ):
        if key in diag:
            parts.append(f"{label}={1 if diag[key] else 0}")
    probes = diag.get("probes")
    if isinstance(probes, dict):
        for label, group, num_key in (
            ("in", "input", "visible"),
            ("send", "send", "enabled"),
            ("resp", "response", "visible"),
        ):
            grp = probes.get(group)
            if isinstance(grp, dict) and "total" in grp:
                parts.append(f"{label}={grp.get(num_key, 0)}/{grp['total']}")
        err_grp = probes.get("error")
        if isinstance(err_grp, dict) and "visible" in err_grp:
            parts.append(f"err={err_grp['visible']}")
    if "elapsed_ms" in diag:
        parts.append(f"{diag['elapsed_ms']}ms")
    return f"[diag: {' '.join(parts)}]" if parts else ""


@dataclass
class BridgeTabState:
    tab_id: str
    conn_id: str
    title: str
    url: str
    adapter_id: str
    enabled: bool = True
    status: str = "ready"
    last_error: str = ""
    last_diagnostics: dict[str, Any] | None = None
    image_attachments: bool = False
    active: bool = False
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @property
    def target_id(self) -> str:
        return f"ext:{self.tab_id}"

    @property
    def model_id(self) -> str:
        return f"bridge/{self.target_id}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.target_id,
            "model_id": self.model_id,
            "source": "extension",
            "tab_id": self.tab_id,
            "conn_id": self.conn_id,
            "title": self.title,
            "url": self.url,
            "adapter_id": self.adapter_id,
            "enabled": self.enabled,
            "status": self.status,
            "last_error": self.last_error,
            "last_diagnostics": self.last_diagnostics,
            "image_attachments": self.image_attachments,
            "active": self.active,
            "updated_at": self.updated_at,
        }


@dataclass
class PendingBridgePrompt:
    conn_id: str
    tab_id: str
    queue: asyncio.Queue[dict[str, Any]] = field(default_factory=asyncio.Queue)


class WebBridgeManager:
    """Coordinate Chrome/Edge Extension tabs, Persistent Playwright sessions, and Webhooks."""

    def __init__(
        self,
        *,
        browser_manager: BrowserSessionManager,
        config_path: Path | None = None,
        project_root: Path = PROJECT_ROOT,
    ) -> None:
        self.browser_manager = browser_manager
        self.project_root = project_root
        self.store = BridgeConfigStore(config_path or get_bridge_config_path(project_root))
        self._connections: dict[str, Any] = {}
        self._tabs: dict[str, BridgeTabState] = {}
        self._pending: dict[str, PendingBridgePrompt] = {}
        self._target_locks: dict[str, asyncio.Lock] = {}
        self._last_sent_at: dict[str, float] = {}
        self._events: deque[dict[str, Any]] = deque(maxlen=40)
        self._pw_adapter_id: str = "deepseek"
        self._pw_status: str = "idle"
        self._pw_error: str = ""

    def _record_event(
        self,
        event_type: str,
        summary: str,
        *,
        ok: bool = True,
        diagnostics: dict[str, Any] | None = None,
    ) -> None:
        event: dict[str, Any] = {
            "id": uuid.uuid4().hex[:10],
            "type": event_type,
            "summary": summary,
            "ok": ok,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if diagnostics:
            event["diagnostics"] = diagnostics
        self._events.appendleft(event)

    def _lock_for(self, target_id: str) -> asyncio.Lock:
        lock = self._target_locks.get(target_id)
        if lock is None:
            lock = asyncio.Lock()
            self._target_locks[target_id] = lock
        return lock

    async def register_connection(self, conn_id: str, websocket: Any) -> None:
        self._connections[conn_id] = websocket
        self._record_event("extension_connected", f"Browser extension client {conn_id} connected.")

    async def unregister_connection(self, conn_id: str) -> None:
        self._connections.pop(conn_id, None)
        for pending in self._pending.values():
            if pending.conn_id == conn_id:
                pending.queue.put_nowait({"type": "prompt_error", "message": "Browser extension disconnected before the reply completed."})
        removed_ids = [
            tid for tid, tab in self._tabs.items() if tab.conn_id == conn_id
        ]
        for tid in removed_ids:
            self._tabs.pop(tid, None)
        if removed_ids:
            self._record_event(
                "extension_disconnected",
                f"Extension {conn_id} disconnected ({len(removed_ids)} tab(s) cleared).",
                ok=False,
            )

    def handle_ws_message(self, conn_id: str, payload: dict[str, Any]) -> None:
        msg_type = str(payload.get("type", "")).strip()
        if msg_type == "register_tabs":
            adapters = self.store.get_adapters()
            tabs_raw = payload.get("tabs") or []
            previous = {tab.tab_id: tab for tab in self._tabs.values() if tab.conn_id == conn_id}
            refreshed: set[str] = set()
            if isinstance(tabs_raw, list):
                for item in tabs_raw:
                    if not isinstance(item, dict):
                        continue
                    raw_tab_id = str(item.get("tab_id") or "").strip()
                    url = str(item.get("url") or "").strip()
                    if not raw_tab_id or not url:
                        continue
                    detected_id = detect_site_adapter_id(url, adapters)
                    raw_adapter = str(item.get("adapter_id") or "").strip().lower()
                    if item.get("manual_adapter") and raw_adapter in adapters:
                        adapter_id = raw_adapter
                    elif detected_id != "custom":
                        adapter_id = detected_id
                    else:
                        adapter_id = "custom"
                    title = str(item.get("title") or url)[:120]
                    tab = previous.get(raw_tab_id) or BridgeTabState(raw_tab_id, conn_id, title, url, adapter_id)
                    tab.title, tab.url, tab.adapter_id = title, url, adapter_id
                    tab.enabled = bool(item.get("enabled", True))
                    tab.image_attachments = payload.get("image_attachments") is True
                    tab.active = item.get("active") is True
                    refreshed.add(raw_tab_id)
                    self._tabs[tab.target_id] = tab
            for tab_id, tab in previous.items():
                if tab_id not in refreshed and self._tabs.get(tab.target_id) is tab:
                    self._tabs.pop(tab.target_id)
            for pending in self._pending.values():
                if pending.conn_id == conn_id and pending.tab_id not in refreshed:
                    pending.queue.put_nowait({
                        "type": "prompt_error", "cancel_local": True,
                        "message": "The paired browser tab was closed or detached before the reply completed.",
                    })
            return

        if msg_type in (
            "prompt_delta",
            "prompt_progress",
            "prompt_replace",
            "prompt_done",
            "prompt_needs_human",
            "prompt_error",
        ):
            request_id = str(payload.get("request_id") or "").strip()
            pending = self._pending.get(request_id)
            if pending is not None and pending.conn_id == conn_id:
                pending.queue.put_nowait(payload)

    async def toggle_tab(self, target_id: str, enabled: bool) -> dict[str, Any]:
        tab = self._tabs.get(target_id)
        if tab is None:
            raise ValueError(f"Bridge tab {target_id!r} is not connected.")
        tab.enabled = bool(enabled)
        tab.updated_at = datetime.now(timezone.utc).isoformat()
        # The extension's storage is the source of truth: every register_tabs
        # snapshot rebuilds tabs from it, so persist the toggle there too or
        # the next snapshot silently re-enables a paused tab.
        ws = self._connections.get(tab.conn_id)
        if ws is not None:
            try:
                await ws.send_json(
                    {"type": "set_tab_enabled", "tab_id": tab.tab_id, "enabled": tab.enabled}
                )
            except Exception:
                pass
        return tab.to_dict()

    def list_targets(self) -> list[dict[str, Any]]:
        targets: list[dict[str, Any]] = []
        for tab in self._tabs.values():
            targets.append(tab.to_dict())

        pw = self.browser_manager.persistent_status()
        if pw.get("active"):
            adapters = self.store.get_adapters()
            detected = detect_site_adapter_id(pw.get("url", ""), adapters)
            adapter_id = self._pw_adapter_id if self._pw_adapter_id in adapters else detected
            targets.append(
                {
                    "id": f"pw:{adapter_id}",
                    "model_id": f"bridge/pw:{adapter_id}",
                    "source": "playwright",
                    "tab_id": "persistent",
                    "conn_id": "playwright",
                    "title": pw.get("title") or f"Playwright ({adapter_id})",
                    "url": pw.get("url", ""),
                    "adapter_id": adapter_id,
                    "enabled": True,
                    "status": self._pw_status,
                    "last_error": self._pw_error,
                    "updated_at": pw.get("updated_at", ""),
                }
            )
        return targets

    def get_available_bridge_models(self) -> list[str]:
        targets = [t for t in self.list_targets() if t.get("enabled", True)]
        if not targets:
            return []
        models = ["bridge/auto"]
        for t in targets:
            mid = str(t["model_id"])
            if mid not in models:
                models.append(mid)
        return models

    def status(self, *, studio_port: int = 4010) -> dict[str, Any]:
        cfg = self.store.load()
        adapters = self.store.get_adapters()
        targets = self.list_targets()
        pw_state = self.browser_manager.persistent_status()
        pw_state["adapter_id"] = self._pw_adapter_id
        pw_state["bridge_status"] = self._pw_status
        pw_state["last_error"] = self._pw_error

        return {
            "pairing_token": cfg["pairing_token"],
            "ws_url": f"ws://127.0.0.1:{studio_port}/api/bridge/ws",
            "extension_dir": str(get_extension_dir(self.project_root)),
            "webhook_url": cfg.get("webhook_url", ""),
            "webhook_secret_configured": bool(cfg.get("webhook_secret")),
            "rate_limit_ms": cfg["rate_limit_ms"],
            "send_history": cfg["send_history"],
            "connected_extensions": len(self._connections),
            "targets": targets,
            "bridge_models": self.get_available_bridge_models(),
            "playwright": pw_state,
            "adapters": list(adapters.values()),
            "recent_events": list(self._events),
        }

    async def open_persistent_session(
        self,
        *,
        adapter_id: str = "deepseek",
        url: str | None = None,
    ) -> dict[str, Any]:
        adapters = self.store.get_adapters()
        chosen_id = adapter_id.strip().lower() or "custom"
        adapter = adapters.get(chosen_id, adapters["custom"])
        target_url = (url or "").strip() or str(adapter["url"])
        state = await self.browser_manager.open_persistent(target_url)
        detected = detect_site_adapter_id(state.get("url", target_url), adapters)
        self._pw_adapter_id = chosen_id if chosen_id != "custom" else detected
        self._pw_status = "ready"
        self._pw_error = ""
        self._record_event("playwright_opened", f"Persistent browser opened {state.get('url', target_url)}.")
        return {**state, "adapter_id": self._pw_adapter_id}

    async def close_persistent_session(self) -> dict[str, Any]:
        state = await self.browser_manager.close_persistent()
        self._pw_status = "idle"
        self._pw_error = ""
        self._record_event("playwright_closed", "Persistent bridge browser closed (profile kept).")
        return state

    def _resolve_target(self, requested_model: str) -> dict[str, Any]:
        name = requested_model.strip()
        if name.startswith("bridge/"):
            selector = name[len("bridge/") :].strip()
        else:
            selector = name

        enabled_targets = [t for t in self.list_targets() if t.get("enabled", True)]
        if not enabled_targets:
            raise RuntimeError(
                "No Web Chat Bridge tab is active. Pair a tab in the SmartCore Browser Extension or open a Playwright Web Chat window first."
            )

        if not selector or selector == "auto":
            active = next((t for t in enabled_targets if t["source"] == "extension" and t.get("active")), None)
            if active is not None:
                return active
            # Older extensions do not announce tab activation.
            ext_ready = [
                t for t in enabled_targets if t["source"] == "extension" and t["status"] == "ready"
            ]
            if ext_ready:
                return ext_ready[0]
            return enabled_targets[0]

        for t in enabled_targets:
            if t["id"] == selector or t["model_id"] == name:
                return t
        for t in enabled_targets:
            if t["adapter_id"] == selector:
                return t

        raise RuntimeError(
            f"Requested bridge target {requested_model!r} is not connected or paused."
        )

    async def dispatch_webhook(self, event_name: str, payload: dict[str, Any]) -> None:
        cfg = self.store.load()
        webhook_url = str(cfg.get("webhook_url") or "").strip()
        if not webhook_url:
            return
        try:
            import httpx

            body_dict = {
                "event": event_name,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                **payload,
            }
            raw_bytes = json.dumps(body_dict, ensure_ascii=False).encode("utf-8")
            headers = {"Content-Type": "application/json"}
            secret = str(cfg.get("webhook_secret") or "").strip()
            if secret:
                sig = hmac.new(secret.encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()
                headers["X-SmartCore-Signature"] = f"sha256={sig}"

            parsed_wh = urlparse(webhook_url)
            is_loopback = (parsed_wh.hostname or "").lower() in ("127.0.0.1", "localhost", "::1")
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(10.0, connect=3.0),
                trust_env=not is_loopback,
            ) as client:
                resp = await client.post(webhook_url, content=raw_bytes, headers=headers)
            self._record_event(
                "webhook_sent",
                f"Webhook {event_name} -> {webhook_url} (HTTP {resp.status_code})",
                ok=200 <= resp.status_code < 300,
            )
        except Exception as exc:
            self._record_event(
                "webhook_failed",
                f"Webhook {event_name} failed: {type(exc).__name__}: {exc}",
                ok=False,
            )

    async def stream_prompt(
        self,
        *,
        requested_model: str,
        messages: list[ChatInputMessage],
        timeout_s: float = 120.0,
    ) -> AsyncIterator[dict[str, Any]]:
        """Route a chat prompt to an active Extension tab or Persistent Playwright chat."""
        cfg = self.store.load()
        adapters = self.store.get_adapters()
        try:
            target = self._resolve_target(requested_model)
            attachment = latest_bridge_attachment(messages)
        except (RuntimeError, ValueError) as exc:
            yield {"type": "error", "message": str(exc)}
            return

        prompt = format_messages_for_web_chat(
            messages,
            send_history=bool(cfg.get("send_history", True)),
        )
        if not prompt:
            yield {"type": "error", "message": "Prompt cannot be empty."}
            return

        target_id = str(target["id"])
        adapter_id = str(target.get("adapter_id") or "custom")
        adapter = adapters.get(adapter_id, adapters["custom"])
        rate_limit_s = float(cfg.get("rate_limit_ms", 1500)) / 1000.0

        async with self._lock_for(target_id):
            last_t = self._last_sent_at.get(target_id, 0.0)
            wait_s = rate_limit_s - (time.monotonic() - last_t)
            if wait_s > 0:
                await asyncio.sleep(wait_s)

            t0 = time.perf_counter()
            yield {
                "type": "meta",
                "model_used": target["model_id"],
                "provider": "web_bridge",
                "key_label": target_id,
                "is_fallback": False,
            }

            stream = self._stream_extension if target["source"] == "extension" else self._stream_persistent
            # Close the selected transport before releasing this target's lock,
            # including when the consumer stops reading a partial response.
            async with aclosing(stream(
                target=target, adapter=adapter, prompt=prompt,
                attachment=attachment, timeout_s=timeout_s, t0=t0,
            )) as events:
                async for event in events:
                    yield event

    async def _completed_reply(
        self, target: dict[str, Any], prompt: str, content: str, latency_ms: float,
    ) -> dict[str, Any]:
        target_id = str(target["id"])
        self._record_event(
            "bridge_chat_ok",
            f"{target['model_id']} replied ({len(content)} chars, {round(latency_ms)}ms).",
        )
        await self.dispatch_webhook(
            "chat.completed",
            {
                "target_id": target_id,
                "model": target["model_id"],
                "prompt_preview": prompt[:240],
                "response": content,
                "latency_ms": round(latency_ms, 1),
            },
        )
        return {
            "type": "done",
            "content": content,
            "model_used": target["model_id"],
            "provider": "web_bridge",
            "key_label": target_id,
            "is_fallback": False,
            "latency_ms": round(latency_ms, 1),
            "total_tokens": 0,
        }

    async def _stream_extension(
        self,
        *,
        target: dict[str, Any],
        adapter: dict[str, Any],
        prompt: str,
        attachment: dict[str, str] | None,
        timeout_s: float,
        t0: float,
    ) -> AsyncIterator[dict[str, Any]]:
        target_id = str(target["id"])
        adapter_id = str(target.get("adapter_id") or "custom")
        tab_state = self._tabs.get(target_id)
        conn_id = str(target["conn_id"])
        ws = self._connections.get(conn_id)
        if ws is None or tab_state is None or tab_state.conn_id != conn_id or not tab_state.enabled:
            yield {
                "type": "error",
                "message": "The paired browser tab became unavailable before the prompt was sent.",
            }
            return
        if attachment and not tab_state.image_attachments:
            yield {
                "type": "error",
                "message": "Reload the updated SmartCore extension and reconnect the tab to send screen images.",
            }
            return

        request_id = uuid.uuid4().hex[:14]
        pending = PendingBridgePrompt(conn_id, str(target["tab_id"]))
        self._pending[request_id] = pending
        tab_state.status = "busy"

        accumulated = ""
        finished = False
        try:
            request = {
                "type": "prompt_request",
                "request_id": request_id,
                "tab_id": pending.tab_id,
                "tab_url": target["url"],
                "adapter": adapter,
                "prompt": prompt,
                "timeout_ms": round(timeout_s * 1000),
            }
            if attachment:
                request["attachment"] = attachment
            await ws.send_json(request)
            # The tab enforces timeout_ms itself and then reports a final
            # reply or a specific error; give that report time to arrive.
            deadline = time.monotonic() + timeout_s + 10.0
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Timed out waiting for response from browser tab.")
                step_timeout = min(remaining, 32.0 if not accumulated else 45.0)
                msg = await asyncio.wait_for(pending.queue.get(), timeout=step_timeout)
                mtype = str(msg.get("type", ""))
                if mtype == "prompt_progress":
                    # Heartbeat from the tab's poll loop (sent every ~5s
                    # while it waits): the next wait_for restarts its step timeout.
                    continue
                if mtype == "prompt_delta":
                    piece = str(msg.get("content") or "")
                    if piece:
                        accumulated += piece
                        yield {"type": "delta", "content": piece}
                elif mtype == "prompt_replace":
                    replaced = str(msg.get("content") or "")
                    if replaced:
                        accumulated = replaced
                        yield {"type": "replace", "content": accumulated}
                elif mtype == "prompt_done":
                    finished = True
                    final_text = str(msg.get("content") or accumulated)
                    if not final_text:
                        raise RuntimeError("The browser returned an empty reply.")
                    if final_text != accumulated:
                        if len(final_text) > len(accumulated) and final_text.startswith(accumulated):
                            extra = final_text[len(accumulated) :]
                            accumulated = final_text
                            yield {"type": "delta", "content": extra}
                        else:
                            accumulated = final_text
                            yield {"type": "replace", "content": accumulated}
                    latency_ms = (time.perf_counter() - t0) * 1000.0
                    self._last_sent_at[target_id] = time.monotonic()
                    if tab_state:
                        tab_state.status = "ready"
                        tab_state.last_error = ""
                        tab_state.last_diagnostics = None
                        tab_state.updated_at = datetime.now(timezone.utc).isoformat()
                    yield await self._completed_reply(target, prompt, accumulated, latency_ms)
                    return
                elif mtype == "prompt_needs_human":
                    finished = True
                    reason = str(
                        msg.get("message")
                        or "Login or human verification is required in the browser tab."
                    )
                    if tab_state:
                        tab_state.status = "needs_human_action"
                        tab_state.last_error = reason
                        tab_state.last_diagnostics = None
                        tab_state.updated_at = datetime.now(timezone.utc).isoformat()
                    self._record_event("bridge_needs_human", reason, ok=False)
                    await self.dispatch_webhook(
                        "bridge.needs_human",
                        {"target_id": target_id, "reason": reason},
                    )
                    yield {"type": "error", "message": reason}
                    return
                elif mtype == "prompt_error":
                    finished = not msg.get("cancel_local", False)
                    err = str(msg.get("message") or "Extension bridge failed.").strip() or "Extension bridge failed."
                    diagnostics = _sanitize_diagnostics(msg.get("diagnostics"))
                    if diagnostics and "[diag:" not in err:
                        summary = _format_diagnostics_summary(diagnostics)
                        if summary:
                            err = f"{err} {summary}"
                    if tab_state:
                        tab_state.status = "error"
                        tab_state.last_error = err
                        tab_state.last_diagnostics = diagnostics
                        tab_state.updated_at = datetime.now(timezone.utc).isoformat()
                    self._record_event("bridge_error", err, ok=False, diagnostics=diagnostics)
                    event: dict[str, Any] = {"type": "error", "message": err}
                    if diagnostics:
                        event["diagnostics"] = diagnostics
                    yield event
                    return
        except asyncio.TimeoutError:
            err_msg = (
                f"Timed out waiting for a reply from browser tab ({adapter_id}). "
                "Make sure the tab is open, signed in, and uses the matching site adapter in the Extension. "
                "If it keeps happening, reload the SmartCore extension and the chat tab."
            )
            if tab_state:
                tab_state.status = "error"
                tab_state.last_error = err_msg
                tab_state.last_diagnostics = None
                tab_state.updated_at = datetime.now(timezone.utc).isoformat()
            self._record_event("bridge_timeout", err_msg, ok=False)
            yield {"type": "error", "message": err_msg}
            return
        except Exception as exc:
            detail = str(exc).strip() or type(exc).__name__
            err_msg = f"Extension bridge error: {detail}"
            if tab_state:
                tab_state.status = "error"
                tab_state.last_error = err_msg
                tab_state.last_diagnostics = None
                tab_state.updated_at = datetime.now(timezone.utc).isoformat()
            self._record_event("bridge_error", err_msg, ok=False)
            yield {"type": "error", "message": err_msg}
            return
        finally:
            self._pending.pop(request_id, None)
            if tab_state and tab_state.status == "busy":
                tab_state.status = "ready"
            if not finished and self._connections.get(conn_id) is ws:
                with suppress(Exception):
                    await asyncio.shield(ws.send_json({"type": "prompt_cancel", "request_id": request_id}))

    async def _stream_persistent(
        self,
        *,
        target: dict[str, Any],
        adapter: dict[str, Any],
        prompt: str,
        attachment: dict[str, str] | None,
        timeout_s: float,
        t0: float,
    ) -> AsyncIterator[dict[str, Any]]:
        target_id = str(target["id"])
        self._pw_status = "busy"
        accumulated = ""
        try:
            async for ev in self.browser_manager.prompt_persistent_chat(
                prompt=prompt,
                adapter=adapter,
                timeout_s=timeout_s,
                gate_detector=detect_human_gate,
                attachment=attachment,
            ):
                if ev["type"] == "delta":
                    piece = str(ev.get("content") or "")
                    if piece:
                        accumulated += piece
                        yield {"type": "delta", "content": piece}
                elif ev["type"] == "replace":
                    accumulated = str(ev.get("content") or "")
                    yield {"type": "replace", "content": accumulated}
                elif ev["type"] == "done":
                    accumulated = str(ev.get("content") or accumulated)
                    latency_ms = (time.perf_counter() - t0) * 1000.0
                    self._last_sent_at[target_id] = time.monotonic()
                    self._pw_status = "ready"
                    self._pw_error = ""
                    yield await self._completed_reply(target, prompt, accumulated, latency_ms)
                    return
                elif ev["type"] == "error":
                    code = str(ev.get("code") or "error")
                    msg = str(ev.get("message") or "Playwright bridge error.")
                    self._pw_status = (
                        "needs_human_action" if code == "needs_human_action" else "error"
                    )
                    self._pw_error = msg
                    self._record_event("bridge_" + code, msg, ok=False)
                    if code == "needs_human_action":
                        await self.dispatch_webhook(
                            "bridge.needs_human",
                            {"target_id": target_id, "reason": msg},
                        )
                    yield {"type": "error", "message": msg}
                    return
        except Exception as exc:
            self._pw_status = "error"
            self._pw_error = str(exc)
            self._record_event("bridge_error", str(exc), ok=False)
            yield {"type": "error", "message": str(exc)}
            return
        finally:
            if self._pw_status == "busy":
                self._pw_status = "ready"
