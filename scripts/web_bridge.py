#!/usr/bin/env python3
"""Local Web Chat Bridge (Extension WebSocket + Persistent Playwright + Outbound Webhooks)."""

from __future__ import annotations

import asyncio
from contextlib import aclosing
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
import sys
import time
from typing import Any, AsyncIterator
import uuid

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agent_protocol import ChatInputMessage  # noqa: E402
from browser_agent import BrowserSessionManager  # noqa: E402
from bridge_adapters import (  # noqa: E402
    DEFAULT_WEB_ADAPTERS as DEFAULT_WEB_ADAPTERS,
    detect_human_gate as detect_human_gate,
    detect_site_adapter_id as detect_site_adapter_id,
)
from bridge_config import (  # noqa: E402
    BridgeConfigStore as BridgeConfigStore,
    PROJECT_ROOT as PROJECT_ROOT,
    get_bridge_config_path as get_bridge_config_path,
    get_extension_dir as get_extension_dir,
)
from bridge_diagnostics import (  # noqa: E402
    _ALLOWED_PROBE_GROUPS as _ALLOWED_PROBE_GROUPS,
    _ALLOWED_PROBE_METRICS as _ALLOWED_PROBE_METRICS,
    _MAX_DIAGNOSTIC_ELAPSED_MS as _MAX_DIAGNOSTIC_ELAPSED_MS,
    _MAX_DIAGNOSTIC_PROBE_COUNT as _MAX_DIAGNOSTIC_PROBE_COUNT,
    _bounded_int as _bounded_int,
    _format_diagnostics_summary as _format_diagnostics_summary,
    _sanitize_diagnostic_url as _sanitize_diagnostic_url,
    _sanitize_diagnostics as _sanitize_diagnostics,
)
from bridge_prompt import (  # noqa: E402
    format_messages_for_web_chat as format_messages_for_web_chat,
    latest_bridge_attachment as latest_bridge_attachment,
)
from bridge_transports import (  # noqa: E402
    BridgeTabState as BridgeTabState,
    PendingBridgePrompt as PendingBridgePrompt,
    complete_bridge_reply as complete_bridge_reply,
    dispatch_bridge_webhook as dispatch_bridge_webhook,
    stream_extension_prompt as stream_extension_prompt,
    stream_persistent_prompt as stream_persistent_prompt,
)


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

    def _set_pw_state(self, status: str, error: str | None = None) -> None:
        self._pw_status = status
        if error is not None:
            self._pw_error = error

    def _get_pw_status(self) -> str:
        return self._pw_status

    async def dispatch_webhook(self, event_name: str, payload: dict[str, Any]) -> None:
        cfg = self.store.load()
        webhook_url = str(cfg.get("webhook_url") or "").strip()
        if not webhook_url:
            return
        await dispatch_bridge_webhook(
            webhook_url=webhook_url,
            webhook_secret=str(cfg.get("webhook_secret") or "").strip(),
            event_name=event_name,
            payload=payload,
            record_event=self._record_event,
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
        return await complete_bridge_reply(
            target=target,
            prompt=prompt,
            content=content,
            latency_ms=latency_ms,
            record_event=self._record_event,
            dispatch_webhook=self.dispatch_webhook,
        )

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
        async with aclosing(
            stream_extension_prompt(
                target=target,
                adapter=adapter,
                prompt=prompt,
                attachment=attachment,
                timeout_s=timeout_s,
                t0=t0,
                tabs=self._tabs,
                connections=self._connections,
                pending_prompts=self._pending,
                last_sent_at=self._last_sent_at,
                record_event=self._record_event,
                dispatch_webhook=self.dispatch_webhook,
                on_completed=self._completed_reply,
                sanitize_diagnostics=_sanitize_diagnostics,
                format_diagnostics_summary=_format_diagnostics_summary,
            )
        ) as events:
            async for event in events:
                yield event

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
        async with aclosing(
            stream_persistent_prompt(
                browser_manager=self.browser_manager,
                target=target,
                adapter=adapter,
                prompt=prompt,
                attachment=attachment,
                timeout_s=timeout_s,
                t0=t0,
                last_sent_at=self._last_sent_at,
                set_pw_state=self._set_pw_state,
                get_pw_status=self._get_pw_status,
                record_event=self._record_event,
                dispatch_webhook=self.dispatch_webhook,
                on_completed=self._completed_reply,
                gate_detector=detect_human_gate,
            )
        ) as events:
            async for event in events:
                yield event
