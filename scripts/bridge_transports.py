"""Transport state, webhook delivery, and prompt streaming helpers for Web Chat Bridge."""

from __future__ import annotations

import asyncio
from contextlib import aclosing, nullcontext, suppress
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import hmac
import json
from pathlib import Path
import sys
import time
from typing import Any, AsyncIterator, Awaitable, Callable, Mapping
from urllib.parse import urlparse
import uuid

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from bridge_adapters import detect_human_gate  # noqa: E402
from bridge_diagnostics import _format_diagnostics_summary, _sanitize_diagnostics  # noqa: E402


EventRecorder = Callable[..., None]
WebhookDispatcher = Callable[[str, dict[str, Any]], Awaitable[None]]
CompletedReplyBuilder = Callable[[dict[str, Any], str, str, float], Awaitable[dict[str, Any]]]


def _noop_record_event(
    event_type: str,
    summary: str,
    *,
    ok: bool = True,
    diagnostics: dict[str, Any] | None = None,
) -> None:
    return None


async def _noop_dispatch_webhook(event_name: str, payload: dict[str, Any]) -> None:
    return None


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


async def dispatch_bridge_webhook(
    *,
    webhook_url: str,
    webhook_secret: str = "",
    event_name: str,
    payload: dict[str, Any],
    record_event: EventRecorder | None = None,
) -> bool:
    """Send an HMAC-signed JSON webhook notification with lazy httpx import."""
    url = str(webhook_url or "").strip()
    if not url:
        return False
    recorder = record_event or _noop_record_event
    try:
        import httpx

        body_dict = {
            "event": event_name,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **payload,
        }
        raw_bytes = json.dumps(body_dict, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        secret = str(webhook_secret or "").strip()
        if secret:
            sig = hmac.new(secret.encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()
            headers["X-SmartCore-Signature"] = f"sha256={sig}"

        parsed_wh = urlparse(url)
        is_loopback = (parsed_wh.hostname or "").lower() in ("127.0.0.1", "localhost", "::1")
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(10.0, connect=3.0),
            trust_env=not is_loopback,
        ) as client:
            resp = await client.post(url, content=raw_bytes, headers=headers)
        ok = 200 <= resp.status_code < 300
        recorder(
            "webhook_sent",
            f"Webhook {event_name} -> {url} (HTTP {resp.status_code})",
            ok=ok,
        )
        return ok
    except Exception as exc:
        recorder(
            "webhook_failed",
            f"Webhook {event_name} failed: {type(exc).__name__}: {exc}",
            ok=False,
        )
        return False


async def complete_bridge_reply(
    *,
    target: Mapping[str, Any],
    prompt: str,
    content: str,
    latency_ms: float,
    record_event: EventRecorder | None = None,
    dispatch_webhook: WebhookDispatcher | None = None,
) -> dict[str, Any]:
    """Record completion telemetry, fire the chat.completed webhook, and build the done event."""
    target_id = str(target["id"])
    recorder = record_event or _noop_record_event
    webhook_fn = dispatch_webhook or _noop_dispatch_webhook
    recorder(
        "bridge_chat_ok",
        f"{target['model_id']} replied ({len(content)} chars, {round(latency_ms)}ms).",
    )
    await webhook_fn(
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


def _update_tab_state(
    tab_state: BridgeTabState | None,
    *,
    status: str,
    last_error: str = "",
    last_diagnostics: dict[str, Any] | None = None,
) -> None:
    if not tab_state:
        return
    tab_state.status = status
    tab_state.last_error = last_error
    tab_state.last_diagnostics = last_diagnostics
    tab_state.updated_at = datetime.now(timezone.utc).isoformat()


def _reconcile_extension_done_text(
    final_text: str,
    accumulated: str,
) -> tuple[str, dict[str, Any] | None]:
    if final_text == accumulated:
        return accumulated, None
    if len(final_text) > len(accumulated) and final_text.startswith(accumulated):
        return final_text, {"type": "delta", "content": final_text[len(accumulated) :]}
    return final_text, {"type": "replace", "content": final_text}


def _format_extension_error(
    msg: Mapping[str, Any],
    *,
    sanitize_diagnostics: Callable[[Any], dict[str, Any] | None],
    format_diagnostics_summary: Callable[[dict[str, Any]], str],
) -> tuple[str, dict[str, Any] | None, bool]:
    finished = not msg.get("cancel_local", False)
    err = str(msg.get("message") or "Extension bridge failed.").strip() or "Extension bridge failed."
    diagnostics = sanitize_diagnostics(msg.get("diagnostics"))
    if diagnostics and "[diag:" not in err:
        summary = format_diagnostics_summary(diagnostics)
        if summary:
            err = f"{err} {summary}"
    return err, diagnostics, finished


def _resolve_completed_callback(
    on_completed: CompletedReplyBuilder | None,
    record_event: EventRecorder,
    dispatch_webhook: WebhookDispatcher,
) -> CompletedReplyBuilder:
    if on_completed is not None:
        return on_completed

    async def _default_completed(
        target_info: dict[str, Any],
        prompt_text: str,
        content_text: str,
        elapsed_ms: float,
    ) -> dict[str, Any]:
        return await complete_bridge_reply(
            target=target_info,
            prompt=prompt_text,
            content=content_text,
            latency_ms=elapsed_ms,
            record_event=record_event,
            dispatch_webhook=dispatch_webhook,
        )

    return _default_completed


async def stream_extension_prompt(
    *,
    target: dict[str, Any],
    adapter: dict[str, Any],
    prompt: str,
    attachment: dict[str, str] | None,
    timeout_s: float,
    t0: float,
    tabs: Mapping[str, BridgeTabState],
    connections: Mapping[str, Any],
    pending_prompts: dict[str, PendingBridgePrompt],
    last_sent_at: dict[str, float],
    record_event: EventRecorder | None = None,
    dispatch_webhook: WebhookDispatcher | None = None,
    on_completed: CompletedReplyBuilder | None = None,
    sanitize_diagnostics: Callable[[Any], dict[str, Any] | None] = _sanitize_diagnostics,
    format_diagnostics_summary: Callable[[dict[str, Any]], str] = _format_diagnostics_summary,
) -> AsyncIterator[dict[str, Any]]:
    """Send a prompt over the paired extension WebSocket and stream incremental responses."""
    recorder = record_event or _noop_record_event
    webhook_fn = dispatch_webhook or _noop_dispatch_webhook
    completed_fn = _resolve_completed_callback(on_completed, recorder, webhook_fn)
    target_id = str(target["id"])
    adapter_id = str(target.get("adapter_id") or "custom")
    tab_state = tabs.get(target_id)
    conn_id = str(target["conn_id"])
    ws = connections.get(conn_id)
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
    pending_prompts[request_id] = pending
    tab_state.status = "busy"

    accumulated = ""
    finished = False
    try:
        request: dict[str, Any] = {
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
                raise asyncio.TimeoutError("Timed out waiting for response from browser tab.")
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
                accumulated, trailing_event = _reconcile_extension_done_text(final_text, accumulated)
                if trailing_event is not None:
                    yield trailing_event
                latency_ms = (time.perf_counter() - t0) * 1000.0
                last_sent_at[target_id] = time.monotonic()
                _update_tab_state(tab_state, status="ready")
                yield await completed_fn(target, prompt, accumulated, latency_ms)
                return
            elif mtype == "prompt_needs_human":
                finished = True
                reason = str(
                    msg.get("message")
                    or "Login or human verification is required in the browser tab."
                )
                _update_tab_state(tab_state, status="needs_human_action", last_error=reason)
                recorder("bridge_needs_human", reason, ok=False)
                await webhook_fn(
                    "bridge.needs_human",
                    {"target_id": target_id, "reason": reason},
                )
                yield {"type": "error", "message": reason}
                return
            elif mtype == "prompt_error":
                err, diagnostics, finished = _format_extension_error(
                    msg,
                    sanitize_diagnostics=sanitize_diagnostics,
                    format_diagnostics_summary=format_diagnostics_summary,
                )
                _update_tab_state(
                    tab_state,
                    status="error",
                    last_error=err,
                    last_diagnostics=diagnostics,
                )
                recorder("bridge_error", err, ok=False, diagnostics=diagnostics)
                event: dict[str, Any] = {"type": "error", "message": err}
                if diagnostics:
                    event["diagnostics"] = diagnostics
                yield event
                return
    except (asyncio.TimeoutError, TimeoutError):
        err_msg = (
            f"Timed out waiting for a reply from browser tab ({adapter_id}). "
            "Make sure the tab is open, signed in, and uses the matching site adapter in the Extension. "
            "If it keeps happening, reload the SmartCore extension and the chat tab."
        )
        _update_tab_state(tab_state, status="error", last_error=err_msg)
        recorder("bridge_timeout", err_msg, ok=False)
        yield {"type": "error", "message": err_msg}
        return
    except Exception as exc:
        detail = str(exc).strip() or type(exc).__name__
        err_msg = f"Extension bridge error: {detail}"
        _update_tab_state(tab_state, status="error", last_error=err_msg)
        recorder("bridge_error", err_msg, ok=False)
        yield {"type": "error", "message": err_msg}
        return
    finally:
        pending_prompts.pop(request_id, None)
        if tab_state and tab_state.status == "busy":
            tab_state.status = "ready"
        if not finished and connections.get(conn_id) is ws:
            with suppress(Exception):
                await asyncio.shield(ws.send_json({"type": "prompt_cancel", "request_id": request_id}))


async def stream_persistent_prompt(
    *,
    browser_manager: Any,
    target: dict[str, Any],
    adapter: dict[str, Any],
    prompt: str,
    attachment: dict[str, str] | None,
    timeout_s: float,
    t0: float,
    last_sent_at: dict[str, float],
    set_pw_state: Callable[[str, str | None], None] | None = None,
    get_pw_status: Callable[[], str] | None = None,
    record_event: EventRecorder | None = None,
    dispatch_webhook: WebhookDispatcher | None = None,
    on_completed: CompletedReplyBuilder | None = None,
    gate_detector: Callable[..., tuple[bool, str]] = detect_human_gate,
) -> AsyncIterator[dict[str, Any]]:
    """Stream a prompt through the persistent Playwright browser session."""
    recorder = record_event or _noop_record_event
    webhook_fn = dispatch_webhook or _noop_dispatch_webhook
    local_status = "busy"

    def _set_state(status: str, error: str | None = None) -> None:
        nonlocal local_status
        local_status = status
        if set_pw_state is not None:
            set_pw_state(status, error)

    completed_fn = _resolve_completed_callback(on_completed, recorder, webhook_fn)
    target_id = str(target["id"])
    _set_state("busy", None)
    accumulated = ""
    try:
        chat_stream = browser_manager.prompt_persistent_chat(
            prompt=prompt,
            adapter=adapter,
            timeout_s=timeout_s,
            gate_detector=gate_detector,
            attachment=attachment,
        )
        close_ctx = aclosing(chat_stream) if hasattr(chat_stream, "aclose") else nullcontext(chat_stream)
        async with close_ctx as events:
            async for ev in events:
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
                    last_sent_at[target_id] = time.monotonic()
                    _set_state("ready", "")
                    yield await completed_fn(target, prompt, accumulated, latency_ms)
                    return
                elif ev["type"] == "error":
                    code = str(ev.get("code") or "error")
                    msg = str(ev.get("message") or "Playwright bridge error.")
                    next_status = "needs_human_action" if code == "needs_human_action" else "error"
                    _set_state(next_status, msg)
                    recorder("bridge_" + code, msg, ok=False)
                    if code == "needs_human_action":
                        await webhook_fn(
                            "bridge.needs_human",
                            {"target_id": target_id, "reason": msg},
                        )
                    yield {"type": "error", "message": msg}
                    return
    except Exception as exc:
        _set_state("error", str(exc))
        recorder("bridge_error", str(exc), ok=False)
        yield {"type": "error", "message": str(exc)}
        return
    finally:
        current_status = get_pw_status() if get_pw_status is not None else local_status
        if current_status == "busy":
            _set_state("ready", None)
