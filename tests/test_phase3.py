from __future__ import annotations

import asyncio
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from agent_protocol import parse_tool_json  # noqa: E402
from browser_agent import BrowserSessionManager, _parse_agent_json  # noqa: E402
import studio_api  # noqa: E402
from studio_models import BridgeAdapterBody  # noqa: E402
from web_bridge import (  # noqa: E402
    BridgeConfigStore,
    DEFAULT_WEB_ADAPTERS,
    WebBridgeManager,
    _sanitize_diagnostics,
    detect_human_gate,
    detect_site_adapter_id,
    format_messages_for_web_chat,
)


class WebBridgeUnitTests(unittest.TestCase):
    def test_bridge_history_drops_duplicate_snapshots_without_cutting_json(self) -> None:
        large_tool = json.dumps({"tool": "write_file", "content": "a" * 1800 + 'text with "quotes" and { braces }'})
        formatted = format_messages_for_web_chat([
            {"role": "user", "content": "old question"},
            *[{"role": "assistant", "content": f"older {i}"} for i in range(5)],
            {"role": "user", "content": "User request:\nOld task\n\nLocal Machine Snapshot:\nOLD SNAPSHOT"},
            {"role": "assistant", "content": large_tool},
            {"role": "user", "content": "User request:\nNew task\n\nLocal Machine Snapshot:\nCURRENT SNAPSHOT"},
            {"role": "assistant", "content": '{"tool":"capture_screen"}'},
            {"role": "user", "content": "Tool result (capture_screen)"},
        ])
        self.assertEqual(formatted.count("Local Machine Snapshot:"), 1)
        self.assertNotIn("OLD SNAPSHOT", formatted)
        self.assertNotIn("old question", formatted)
        self.assertIn(large_tool, formatted)
        self.assertIn("[Current Request]\nUser request:\nNew task", formatted)
        self.assertTrue(formatted.endswith("Tool result (capture_screen)"))

    def test_shared_agent_parser_preserves_first_complete_directive(self) -> None:
        reply = json.dumps({"tool": "done", "answer": 'Exact text with quotes " and braces }.'})
        raw = "```json\n" + reply + '\n``` trailing {"tool":"run_terminal","command":"other"}'
        self.assertEqual(parse_tool_json(raw)["answer"], 'Exact text with quotes " and braces }.')
        self.assertEqual(parse_tool_json(raw)["tool"], "done")
        legacy = json.dumps({"action": "click", "selector": '[title="{x}"]'})
        self.assertEqual(_parse_agent_json(f"text {legacy} trailing")["action"], "click")

    def test_extension_attachment_is_bound_to_its_connection_and_disconnect_is_immediate(self) -> None:
        async def exercise(root: Path) -> None:
            browser = BrowserSessionManager(media_dir=root, profile_dir=root / "profile")
            manager = WebBridgeManager(browser_manager=browser, config_path=root / "bridge.json", project_root=root)
            sent = asyncio.Queue()

            class Socket:
                async def send_json(self, payload):
                    await sent.put(payload)

            await manager.register_connection("primary", Socket())
            await manager.register_connection("other", Socket())
            manager.handle_ws_message("primary", {"type": "register_tabs", "image_attachments": True, "tabs": [
                {"tab_id": "7", "url": "https://gemini.google.com/app"},
            ]})
            messages = [{"role": "user", "content": [
                {"type": "text", "text": "Inspect the screen"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}},
            ]}]
            stream = manager.stream_prompt(requested_model="bridge/ext:7", messages=messages, timeout_s=5)
            self.assertEqual((await anext(stream))["type"], "meta")
            reply = asyncio.create_task(anext(stream))
            packet = await asyncio.wait_for(sent.get(), timeout=1)
            self.assertEqual(packet["attachment"]["base64"], "iVBORw0KGgo=")
            self.assertNotIn("base64", packet["prompt"])
            manager.handle_ws_message("other", {"type": "prompt_done", "request_id": packet["request_id"], "content": "Wrong browser"})
            await asyncio.sleep(0)
            self.assertFalse(reply.done())
            await manager.unregister_connection("primary")
            result = await asyncio.wait_for(reply, timeout=1)
            self.assertEqual(result["type"], "error")
            self.assertIn("disconnected", result["message"])
            await stream.aclose()

        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(exercise(Path(folder)))

    def test_closing_partial_reply_cancels_request_and_releases_tab(self) -> None:
        async def exercise(root: Path) -> None:
            manager = WebBridgeManager(
                browser_manager=BrowserSessionManager(media_dir=root, profile_dir=root / "profile"),
                config_path=root / "bridge.json",
                project_root=root,
            )
            sent = []

            class Socket:
                async def send_json(self, packet):
                    sent.append(packet)
                    if packet["type"] == "prompt_request":
                        manager.handle_ws_message("primary", {
                            "type": "prompt_delta", "request_id": packet["request_id"], "content": "partial",
                        })

            await manager.register_connection("primary", Socket())
            manager.handle_ws_message("primary", {"type": "register_tabs", "tabs": [
                {"tab_id": "7", "url": "https://gemini.google.com/app"},
            ]})
            stream = manager.stream_prompt(
                requested_model="bridge/ext:7", messages=[{"role": "user", "content": "test"}],
            )
            self.assertEqual((await anext(stream))["type"], "meta")
            self.assertEqual(await asyncio.wait_for(anext(stream), 2), {"type": "delta", "content": "partial"})
            await stream.aclose()
            self.assertEqual(sent[1:], [{"type": "prompt_cancel", "request_id": sent[0]["request_id"]}])
            self.assertFalse(manager._pending)
            self.assertFalse(manager._lock_for("ext:7").locked())
            self.assertEqual(manager._tabs["ext:7"].status, "ready")

        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(exercise(Path(folder)))

    def test_detect_site_adapter_id(self) -> None:
        self.assertEqual(detect_site_adapter_id("https://chat.deepseek.com/a/chat/s/1"), "deepseek")
        self.assertEqual(detect_site_adapter_id("https://gemini.google.com/app"), "gemini")
        self.assertEqual(detect_site_adapter_id("https://chatgpt.com/c/abc"), "chatgpt")
        self.assertEqual(detect_site_adapter_id("https://claude.ai/new"), "claude")
        self.assertEqual(detect_site_adapter_id("https://chat.qwen.ai/"), "qwen")
        self.assertEqual(detect_site_adapter_id("https://huggingface.co/chat"), "huggingchat")
        self.assertEqual(detect_site_adapter_id("https://my-local-ui.test/chat"), "custom")

    def test_detect_human_gate_blocks_challenges_and_logins(self) -> None:
        blocked, _ = detect_human_gate(
            title="Just a moment...",
            url="https://chat.deepseek.com",
            body_text="Checking your browser before accessing",
            challenge_markers=["[class*='cf-turnstile']"],
        )
        self.assertTrue(blocked)

        login_blocked, _ = detect_human_gate(
            title="Sign in",
            url="https://chat.example.com/login",
            body_text="Enter your password",
            has_password_input=True,
        )
        self.assertTrue(login_blocked)

        ok, reason = detect_human_gate(
            title="DeepSeek - Into the Unknown",
            url="https://chat.deepseek.com",
            body_text="Sure! Wait " + ("word " * 180) + "just a moment while I explain Cloudflare DNS.",
            has_password_input=False,
            challenge_markers=[],
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "")

        cf_blocked, _ = detect_human_gate(
            title="Just a moment...",
            url="https://chat.deepseek.com",
            body_text="Checking security...",
            has_password_input=False,
            challenge_markers=[],
        )
        self.assertTrue(cf_blocked)

    def test_format_messages_for_web_chat(self) -> None:
        msgs = [
            {"role": "system", "content": "Be concise."},
            {"role": "user", "content": "Hi"},
            {"role": "assistant", "content": "Hello"},
            {"role": "user", "content": "Summarize"},
        ]
        with_history = format_messages_for_web_chat(msgs, send_history=True)
        self.assertIn("[System Instructions]", with_history)
        self.assertIn("Assistant: Hello", with_history)
        self.assertIn("[Current Request]\nSummarize", with_history)

        latest_only = format_messages_for_web_chat(msgs, send_history=False)
        self.assertNotIn("Assistant: Hello", latest_only)
        self.assertIn("Summarize", latest_only)

    def test_bridge_config_store_token_webhook_and_adapters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = BridgeConfigStore(Path(tmp) / "bridge_config.json")
            cfg = store.load()
            self.assertTrue(cfg["pairing_token"].startswith("scb_"))
            self.assertTrue(store.verify_token(cfg["pairing_token"]))
            self.assertFalse(store.verify_token("wrong-token"))

            rotated = store.rotate_token()
            self.assertNotEqual(rotated, cfg["pairing_token"])
            self.assertTrue(store.verify_token(rotated))

            with self.assertRaises(ValueError):
                store.update({"webhook_url": "javascript:alert(1)"})

            updated = store.update({"webhook_url": "http://127.0.0.1:5678/hook", "rate_limit_ms": 900})
            self.assertEqual(updated["webhook_url"], "http://127.0.0.1:5678/hook")
            self.assertEqual(updated["rate_limit_ms"], 900)

            adapters = store.save_adapter(
                "local_chat",
                {
                    "name": "Local Ollama UI",
                    "url": "http://127.0.0.1:3000",
                    "input_selectors": ["#prompt"],
                    "response_selectors": [".reply"],
                },
            )
            self.assertIn("local_chat", adapters)
            self.assertEqual(adapters["local_chat"]["input_selectors"], ["#prompt"])

            stored_defaults = store.save_adapter("custom", {
                "response_selectors": [
                    "[data-message-author-role='assistant']", "[data-role='assistant']", ".assistant-message", ".markdown-body", "article",
                ],
            })
            self.assertIn("[data-message-role='assistant']", stored_defaults["custom"]["response_selectors"])
            custom = store.save_adapter("custom", {"response_selectors": [".my-reply"]})
            self.assertEqual(custom["custom"]["response_selectors"], [".my-reply"])

            for builtin_id in ("deepseek", "gemini", "chatgpt", "claude", "qwen", "huggingchat", "custom"):
                self.assertTrue(DEFAULT_WEB_ADAPTERS[builtin_id].get("error_selectors"), builtin_id)

            saved_err = store.save_adapter(
                "err_aware",
                {
                    "name": "Error Aware UI",
                    "url": "http://127.0.0.1:3001",
                    "error_selectors": [" .toast-error ", "[role='alert']", ""],
                },
            )
            self.assertEqual(saved_err["err_aware"]["error_selectors"], [".toast-error", "[role='alert']"])
            reloaded = BridgeConfigStore(Path(tmp) / "bridge_config.json").get_adapters()
            self.assertEqual(reloaded["err_aware"]["error_selectors"], [".toast-error", "[role='alert']"])
            if importlib.util.find_spec("pydantic") is not None:
                body = BridgeAdapterBody(id="err_aware", error_selectors=[".banner-err"])
                self.assertEqual(body.error_selectors, [".banner-err"])
                self.assertIsNone(BridgeAdapterBody(id="err_aware").error_selectors)

    def test_register_tabs_auto_corrects_stale_adapter_unless_manual(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mgr = WebBridgeManager(
                browser_manager=BrowserSessionManager(media_dir=root, profile_dir=root / "profile"),
                config_path=root / "bridge_config.json",
                project_root=root,
            )
            mgr.handle_ws_message(
                "c1",
                {
                    "type": "register_tabs",
                    "tabs": [
                        {
                            "tab_id": "10",
                            "title": "Google Gemini",
                            "url": "https://gemini.google.com/app",
                            "adapter_id": "deepseek",
                            "manual_adapter": False,
                            "enabled": True,
                        },
                        {
                            "tab_id": "11",
                            "title": "Custom Locked",
                            "url": "https://gemini.google.com/app",
                            "adapter_id": "custom",
                            "manual_adapter": True,
                            "active": True,
                            "enabled": True,
                        },
                    ],
                },
            )
            targets = {t["id"]: t for t in mgr.list_targets()}
            self.assertEqual(targets["ext:10"]["adapter_id"], "gemini")
            self.assertEqual(targets["ext:11"]["adapter_id"], "custom")
            self.assertEqual(mgr._resolve_target("bridge/auto")["id"], "ext:11")

    def test_prompt_error_diagnostics_propagate_to_tab_and_events(self) -> None:
        async def exercise(root: Path) -> None:
            manager = WebBridgeManager(
                browser_manager=BrowserSessionManager(media_dir=root, profile_dir=root / "profile"),
                config_path=root / "bridge.json",
                project_root=root,
            )
            sent: list[dict[str, object]] = []
            diag_payload = {
                "stage": "submit",
                "adapter_id": "chatgpt",
                "url": "https://chatgpt.com/",
                "submit_mode": "none",
                "saw_generating": False,
                "saw_reply_node": False,
                "confirmed_submission": False,
                "elapsed_ms": 2310,
                "reject_reason": "send_button_unavailable",
                "probes": {
                    "input": {"total": 1, "visible": 1, "enabled": 1, "matched": 1},
                    "send": {"total": 2, "visible": 1, "enabled": 0, "matched": 1},
                    "response": {"total": 0, "visible": 0, "enabled": 0, "matched": 0},
                    "error": {"total": 0, "visible": 0, "enabled": 0, "matched": 0},
                },
            }

            class Socket:
                async def send_json(self, packet: dict[str, object]) -> None:
                    sent.append(packet)
                    if packet.get("type") == "prompt_request":
                        manager.handle_ws_message(
                            "c1",
                            {
                                "type": "prompt_error",
                                "request_id": packet["request_id"],
                                "message": "Could not find an enabled Send button.",
                                "diagnostics": diag_payload,
                            },
                        )

            await manager.register_connection("c1", Socket())
            manager.handle_ws_message(
                "c1",
                {"type": "register_tabs", "tabs": [{"tab_id": "9", "url": "https://chatgpt.com"}]},
            )
            events: list[dict[str, object]] = []
            async for ev in manager.stream_prompt(
                requested_model="bridge/ext:9",
                messages=[{"role": "user", "content": "hello"}],
            ):
                events.append(ev)

            err_ev = events[-1]
            self.assertEqual(err_ev["type"], "error")
            self.assertIn("Could not find an enabled Send button.", str(err_ev["message"]))
            self.assertIn("stage=submit", str(err_ev["message"]))
            self.assertEqual(err_ev["diagnostics"], diag_payload)

            target = manager.list_targets()[0]
            self.assertEqual(target["status"], "error")
            self.assertIn("stage=submit", target["last_error"])
            self.assertIn("reason=send_button_unavailable", target["last_error"])
            self.assertEqual(target["last_diagnostics"], diag_payload)

            recent = manager.status()["recent_events"][0]
            self.assertEqual(recent["type"], "bridge_error")
            self.assertFalse(recent["ok"])
            self.assertIn("stage=submit", recent["summary"])
            self.assertEqual(recent["diagnostics"], diag_payload)

        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(exercise(Path(folder)))

    def test_sanitize_diagnostics_adversarial_inputs(self) -> None:
        self.assertIsNone(_sanitize_diagnostics(None))
        self.assertIsNone(_sanitize_diagnostics(["not", "a", "dict"]))
        self.assertIsNone(_sanitize_diagnostics({}))
        self.assertIsNone(_sanitize_diagnostics({"unknown": "ignored"}))

        sanitized = _sanitize_diagnostics({
            "stage": {"nested": "bad"},
            "adapter_id": ["list-bad"],
            "submit_mode": "button",
            "reject_reason": "no_reply",
            "url": "https://alice:topsecret@chatgpt.com/c/123?token=secret#frag",
            "saw_generating": "not-a-bool",
            "saw_reply_node": True,
            "elapsed_ms": 10**5000,
            "extra_top_key": "should-be-dropped",
            "probes": {
                "input": {
                    "total": float("inf"),
                    "visible": float("nan"),
                    "enabled": True,
                    "matched": 10**5000,
                    "rogue_metric": 5,
                },
                "send": {
                    "total": -4,
                    "visible": 2,
                    "enabled": False,
                    "matched": "3",
                },
                "evil_group": {"total": 999},
                123: {"total": 1},
            },
        })
        self.assertIsNotNone(sanitized)
        assert sanitized is not None
        self.assertNotIn("stage", sanitized)
        self.assertNotIn("adapter_id", sanitized)
        self.assertNotIn("extra_top_key", sanitized)
        self.assertNotIn("saw_generating", sanitized)
        self.assertEqual(sanitized["submit_mode"], "button")
        self.assertEqual(sanitized["reject_reason"], "no_reply")
        self.assertTrue(sanitized["saw_reply_node"])
        self.assertEqual(sanitized["url"], "https://chatgpt.com/c/123")
        self.assertNotIn("alice", sanitized["url"])
        self.assertNotIn("topsecret", sanitized["url"])
        self.assertNotIn("token", sanitized["url"])
        self.assertNotIn("frag", sanitized["url"])
        self.assertEqual(sanitized["elapsed_ms"], 86_400_000)
        self.assertEqual(set(sanitized["probes"].keys()), {"input", "send"})
        self.assertEqual(sanitized["probes"]["input"], {"matched": 1_000_000})
        self.assertEqual(sanitized["probes"]["send"], {"total": 0, "visible": 2, "matched": 3})

        # Non-finite elapsed_ms and bool/huge-string/invalid URLs are dropped safely.
        edge = _sanitize_diagnostics({
            "url": "javascript:alert(1)",
            "elapsed_ms": float("inf"),
            "probes": {"response": {"total": float("-inf"), "visible": True, "matched": "1" + "0" * 5000}},
        })
        self.assertIsNone(edge)

        about = _sanitize_diagnostics({"url": ["not-a-str"]})
        self.assertIsNone(about)
        self.assertIsNone(_sanitize_diagnostics({"url": "https://[::1/bad"}))
        about_ok = _sanitize_diagnostics({"url": "about:blank?q=1#h", "elapsed_ms": float("nan")})
        self.assertEqual(about_ok, {"url": "about:blank"})
        # Verify sanitized payload always serializes cleanly with json.dumps.
        self.assertTrue(json.dumps(sanitized))

    def test_extracted_bridge_modules_and_web_bridge_reexports(self) -> None:
        import bridge_adapters
        import bridge_config
        import bridge_diagnostics
        import bridge_prompt
        import bridge_transports
        import web_bridge

        for name in (
            "_ALLOWED_PROBE_GROUPS",
            "_ALLOWED_PROBE_METRICS",
            "_MAX_DIAGNOSTIC_ELAPSED_MS",
            "_MAX_DIAGNOSTIC_PROBE_COUNT",
            "_bounded_int",
            "_sanitize_diagnostic_url",
            "_sanitize_diagnostics",
            "_format_diagnostics_summary",
        ):
            self.assertIs(getattr(web_bridge, name), getattr(bridge_diagnostics, name), name)

        for name in ("BridgeTabState", "PendingBridgePrompt"):
            self.assertIs(getattr(web_bridge, name), getattr(bridge_transports, name), name)

        for name in ("DEFAULT_WEB_ADAPTERS", "detect_human_gate", "detect_site_adapter_id"):
            self.assertIs(getattr(web_bridge, name), getattr(bridge_adapters, name), name)

        for name in ("BridgeConfigStore", "PROJECT_ROOT", "get_bridge_config_path", "get_extension_dir"):
            self.assertIs(getattr(web_bridge, name), getattr(bridge_config, name), name)

        self.assertIs(web_bridge.format_messages_for_web_chat, bridge_prompt.format_messages_for_web_chat)
        self.assertIs(web_bridge.latest_bridge_attachment, bridge_prompt.latest_bridge_attachment)
        self.assertIs(web_bridge.WebBridgeManager, WebBridgeManager)

        summary = bridge_diagnostics._format_diagnostics_summary({
            "stage": "await_reply",
            "adapter_id": "chatgpt",
            "reject_reason": "timeout",
            "submit_mode": "enter",
            "saw_generating": True,
            "saw_reply_node": False,
            "confirmed_submission": True,
            "elapsed_ms": 420,
            "probes": {
                "input": {"total": 1, "visible": 1},
                "send": {"total": 2, "enabled": 1},
                "response": {"total": 3, "visible": 2},
                "error": {"visible": 0},
            },
        })
        self.assertEqual(
            summary,
            "[diag: stage=await_reply adapter=chatgpt reason=timeout submit=enter "
            "gen=1 reply=0 confirmed=1 in=1/1 send=1/2 resp=2/3 err=0 420ms]",
        )

    def test_bridge_transports_contracts_and_persistent_delegation(self) -> None:
        from bridge_transports import BridgeTabState, PendingBridgePrompt, dispatch_bridge_webhook

        tab = BridgeTabState(
            tab_id="42",
            conn_id="c-1",
            title="Chat",
            url="https://chat.deepseek.com",
            adapter_id="deepseek",
        )
        self.assertEqual(tab.target_id, "ext:42")
        self.assertEqual(tab.model_id, "bridge/ext:42")
        self.assertEqual(tab.to_dict()["source"], "extension")
        pending = PendingBridgePrompt("c-1", "42")
        self.assertEqual(pending.tab_id, "42")

        async def exercise(root: Path) -> None:
            self.assertFalse(await dispatch_bridge_webhook(webhook_url="   ", event_name="noop", payload={}))

            class FakeBrowserManager:
                def __init__(self) -> None:
                    self.mode = "ok"

                def persistent_status(self) -> dict[str, object]:
                    return {"active": True, "url": "https://chat.deepseek.com", "title": "DeepSeek"}

                async def prompt_persistent_chat(self, **_kwargs):
                    yield {"type": "delta", "content": "Hello "}
                    if self.mode == "close_early":
                        await asyncio.sleep(10)
                        return
                    if self.mode == "human_gate":
                        yield {"type": "error", "code": "needs_human_action", "message": "Verify human"}
                        return
                    yield {"type": "done", "content": "Hello World"}

            fake_browser = FakeBrowserManager()
            manager = WebBridgeManager(
                browser_manager=fake_browser,  # type: ignore[arg-type]
                config_path=root / "bridge.json",
                project_root=root,
            )
            webhooks: list[tuple[str, dict[str, object]]] = []

            async def fake_webhook(event_name: str, payload: dict[str, object]) -> None:
                webhooks.append((event_name, payload))

            manager.dispatch_webhook = fake_webhook  # type: ignore[method-assign]

            events: list[dict[str, object]] = []
            async for ev in manager.stream_prompt(
                requested_model="bridge/pw:deepseek",
                messages=[{"role": "user", "content": "hi"}],
            ):
                events.append(ev)
            self.assertEqual(events[-1]["type"], "done")
            self.assertEqual(events[-1]["content"], "Hello World")
            self.assertEqual(manager._pw_status, "ready")
            self.assertEqual(manager._pw_error, "")
            self.assertEqual(webhooks[-1][0], "chat.completed")

            fake_browser.mode = "human_gate"
            manager._last_sent_at.clear()
            gate_events: list[dict[str, object]] = []
            async for ev in manager.stream_prompt(
                requested_model="bridge/pw:deepseek",
                messages=[{"role": "user", "content": "hi"}],
            ):
                gate_events.append(ev)
            self.assertEqual(gate_events[-1], {"type": "error", "message": "Verify human"})
            self.assertEqual(manager._pw_status, "needs_human_action")
            self.assertEqual(manager._pw_error, "Verify human")
            self.assertEqual(webhooks[-1][0], "bridge.needs_human")

            fake_browser.mode = "close_early"
            manager._last_sent_at.clear()
            partial = manager.stream_prompt(
                requested_model="bridge/pw:deepseek",
                messages=[{"role": "user", "content": "hi"}],
            )
            self.assertEqual((await anext(partial))["type"], "meta")
            self.assertEqual((await anext(partial))["type"], "delta")
            self.assertEqual(manager._pw_status, "busy")
            await partial.aclose()
            self.assertEqual(manager._pw_status, "ready")

        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(exercise(Path(folder)))

    def test_dispatch_bridge_webhook_hmac_trust_env_and_missing_httpx(self) -> None:
        from bridge_transports import dispatch_bridge_webhook

        async def exercise() -> None:
            recorded: list[tuple[str, str, bool]] = []

            def record_event(event_type: str, summary: str, *, ok: bool = True, diagnostics=None) -> None:
                recorded.append((event_type, summary, ok))

            # Missing httpx dependency degrades gracefully without raising.
            with patch.dict(sys.modules, {"httpx": None}):
                ok_missing = await dispatch_bridge_webhook(
                    webhook_url="http://127.0.0.1:9999/hook",
                    webhook_secret="secret",
                    event_name="chat.completed",
                    payload={"target_id": "ext:1"},
                    record_event=record_event,
                )
            self.assertFalse(ok_missing)
            self.assertEqual(recorded[-1][0], "webhook_failed")
            self.assertFalse(recorded[-1][2])

            calls: list[dict[str, object]] = []
            next_status = {"code": 200}

            class FakeAsyncClient:
                def __init__(self, *, timeout=None, trust_env=True) -> None:
                    self.timeout = timeout
                    self.trust_env = trust_env

                async def __aenter__(self) -> "FakeAsyncClient":
                    return self

                async def __aexit__(self, *_args: object) -> None:
                    return None

                async def post(self, url: str, *, content: bytes, headers: dict[str, str]):
                    calls.append({
                        "url": url,
                        "content": content,
                        "headers": dict(headers),
                        "trust_env": self.trust_env,
                        "timeout": self.timeout,
                    })
                    return types.SimpleNamespace(status_code=next_status["code"])

            fake_httpx = types.SimpleNamespace(
                AsyncClient=FakeAsyncClient,
                Timeout=lambda total, connect=None: (total, connect),
            )

            with patch.dict(sys.modules, {"httpx": fake_httpx}):
                secret = "unit-hook-secret"
                for loopback_url in (
                    "http://127.0.0.1:5678/hook",
                    "http://localhost:5678/hook",
                    "http://[::1]:5678/hook",
                ):
                    ok = await dispatch_bridge_webhook(
                        webhook_url=loopback_url,
                        webhook_secret=secret,
                        event_name="chat.completed",
                        payload={"reply": "سلام"},
                        record_event=record_event,
                    )
                    self.assertTrue(ok)
                    call = calls[-1]
                    self.assertFalse(call["trust_env"], loopback_url)
                    raw_body = call["content"]
                    assert isinstance(raw_body, bytes)
                    expected_sig = "sha256=" + hmac.new(
                        secret.encode("utf-8"), raw_body, hashlib.sha256
                    ).hexdigest()
                    self.assertEqual(call["headers"]["Content-Type"], "application/json")
                    self.assertEqual(call["headers"]["X-SmartCore-Signature"], expected_sig)
                    self.assertEqual(json.loads(raw_body.decode("utf-8"))["event"], "chat.completed")
                    self.assertEqual(recorded[-1][0], "webhook_sent")
                    self.assertTrue(recorded[-1][2])

                next_status["code"] = 503
                ok_remote = await dispatch_bridge_webhook(
                    webhook_url="https://hooks.example.com/smartcore",
                    webhook_secret="",
                    event_name="bridge.needs_human",
                    payload={"target_id": "ext:9"},
                    record_event=record_event,
                )
                self.assertFalse(ok_remote)
                remote_call = calls[-1]
                self.assertTrue(remote_call["trust_env"])
                self.assertNotIn("X-SmartCore-Signature", remote_call["headers"])
                self.assertEqual(recorded[-1][0], "webhook_sent")
                self.assertFalse(recorded[-1][2])

        asyncio.run(exercise())

    def test_stream_extension_prompt_timeout_and_cancel_paths(self) -> None:
        from bridge_transports import BridgeTabState, PendingBridgePrompt, stream_extension_prompt

        async def exercise() -> None:
            def make_state():
                tab = BridgeTabState(
                    tab_id="7",
                    conn_id="c1",
                    title="ChatGPT",
                    url="https://chatgpt.com",
                    adapter_id="chatgpt",
                )
                sent: list[dict[str, object]] = []

                class Socket:
                    async def send_json(self, packet: dict[str, object]) -> None:
                        sent.append(packet)

                ws = Socket()
                tabs = {tab.target_id: tab}
                conns = {"c1": ws}
                pending: dict[str, PendingBridgePrompt] = {}
                last_sent: dict[str, float] = {}
                events: list[tuple[str, str, bool]] = []
                target = tab.to_dict()
                adapter = DEFAULT_WEB_ADAPTERS["chatgpt"]
                return tab, sent, ws, tabs, conns, pending, last_sent, events, target, adapter

            def recorder(events):
                def _rec(ev_type: str, summary: str, *, ok: bool = True, diagnostics=None) -> None:
                    events.append((ev_type, summary, ok))
                return _rec

            # 1) Deadline exhaustion (remaining <= 0) raises & catches timeout cleanly
            tab, sent, ws, tabs, conns, pending, last_sent, events, target, adapter = make_state()
            out_deadline = [
                ev async for ev in stream_extension_prompt(
                    target=target, adapter=adapter, prompt="hi", attachment=None,
                    timeout_s=-20.0, t0=0.0, tabs=tabs, connections=conns,
                    pending_prompts=pending, last_sent_at=last_sent, record_event=recorder(events),
                )
            ]
            self.assertEqual(len(out_deadline), 1)
            self.assertEqual(out_deadline[0]["type"], "error")
            self.assertIn("Timed out waiting", out_deadline[0]["message"])
            self.assertEqual(tab.status, "error")
            self.assertEqual(events[-1][0], "bridge_timeout")
            self.assertEqual([p["type"] for p in sent], ["prompt_request", "prompt_cancel"])
            self.assertFalse(pending)

            # 2) Builtin TimeoutError (Python 3.10 compatibility where TimeoutError != asyncio.TimeoutError)
            tab, sent, ws, tabs, conns, pending, last_sent, events, target, adapter = make_state()

            async def _timeout_wait_for(coro, timeout=None):
                coro.close()
                raise TimeoutError("py310-builtin-timeout")

            with patch("bridge_transports.asyncio.wait_for", side_effect=_timeout_wait_for):
                out_builtin = [
                    ev async for ev in stream_extension_prompt(
                        target=target, adapter=adapter, prompt="hi", attachment=None,
                        timeout_s=5.0, t0=0.0, tabs=tabs, connections=conns,
                        pending_prompts=pending, last_sent_at=last_sent, record_event=recorder(events),
                    )
                ]
            self.assertEqual(out_builtin[0]["type"], "error")
            self.assertIn("Timed out waiting", out_builtin[0]["message"])
            self.assertEqual(tab.status, "error")
            self.assertEqual(events[-1][0], "bridge_timeout")
            self.assertEqual([p["type"] for p in sent], ["prompt_request", "prompt_cancel"])

            # 3) prompt_error without cancel_local finishes without sending spurious prompt_cancel
            tab, sent, ws, tabs, conns, pending, last_sent, events, target, adapter = make_state()

            class ErrorSocket:
                async def send_json(self, packet: dict[str, object]) -> None:
                    sent.append(packet)
                    if packet.get("type") == "prompt_request":
                        pending[str(packet["request_id"])].queue.put_nowait({
                            "type": "prompt_error",
                            "request_id": packet["request_id"],
                            "message": "Model refused prompt.",
                        })

            conns["c1"] = ErrorSocket()
            out_err = [
                ev async for ev in stream_extension_prompt(
                    target=target, adapter=adapter, prompt="hi", attachment=None,
                    timeout_s=5.0, t0=0.0, tabs=tabs, connections=conns,
                    pending_prompts=pending, last_sent_at=last_sent, record_event=recorder(events),
                )
            ]
            self.assertEqual(out_err, [{"type": "error", "message": "Model refused prompt."}])
            self.assertEqual(tab.status, "error")
            self.assertEqual([p["type"] for p in sent], ["prompt_request"])

            # 4) prompt_error with cancel_local=True emits prompt_cancel while ws remains connected
            tab, sent, ws, tabs, conns, pending, last_sent, events, target, adapter = make_state()

            class CancelLocalSocket:
                async def send_json(self, packet: dict[str, object]) -> None:
                    sent.append(packet)
                    if packet.get("type") == "prompt_request":
                        pending[str(packet["request_id"])].queue.put_nowait({
                            "type": "prompt_error",
                            "cancel_local": True,
                            "request_id": packet["request_id"],
                            "message": "Tab detached.",
                        })

            conns["c1"] = CancelLocalSocket()
            out_cancel_local = [
                ev async for ev in stream_extension_prompt(
                    target=target, adapter=adapter, prompt="hi", attachment=None,
                    timeout_s=5.0, t0=0.0, tabs=tabs, connections=conns,
                    pending_prompts=pending, last_sent_at=last_sent, record_event=recorder(events),
                )
            ]
            self.assertEqual(out_cancel_local, [{"type": "error", "message": "Tab detached."}])
            self.assertEqual([p["type"] for p in sent], ["prompt_request", "prompt_cancel"])

            # 5) Client/consumer disconnect while ws is still connected sends prompt_cancel;
            #    if ws disconnected before consumer closes, no prompt_cancel is attempted.
            tab, sent, ws, tabs, conns, pending, last_sent, events, target, adapter = make_state()
            stream_conn = stream_extension_prompt(
                target=target, adapter=adapter, prompt="hi", attachment=None,
                timeout_s=5.0, t0=0.0, tabs=tabs, connections=conns,
                pending_prompts=pending, last_sent_at=last_sent, record_event=recorder(events),
            )
            step = asyncio.create_task(anext(stream_conn))
            await asyncio.sleep(0)
            req_id = str(sent[0]["request_id"])
            pending[req_id].queue.put_nowait({"type": "prompt_delta", "content": "part"})
            self.assertEqual(await step, {"type": "delta", "content": "part"})
            await stream_conn.aclose()
            self.assertEqual([p["type"] for p in sent], ["prompt_request", "prompt_cancel"])
            self.assertEqual(tab.status, "ready")

            tab, sent, ws, tabs, conns, pending, last_sent, events, target, adapter = make_state()
            stream_disc = stream_extension_prompt(
                target=target, adapter=adapter, prompt="hi", attachment=None,
                timeout_s=5.0, t0=0.0, tabs=tabs, connections=conns,
                pending_prompts=pending, last_sent_at=last_sent, record_event=recorder(events),
            )
            step_disc = asyncio.create_task(anext(stream_disc))
            await asyncio.sleep(0)
            req_id_disc = str(sent[0]["request_id"])
            pending[req_id_disc].queue.put_nowait({"type": "prompt_delta", "content": "part"})
            self.assertEqual(await step_disc, {"type": "delta", "content": "part"})
            conns.pop("c1", None)
            await stream_disc.aclose()
            self.assertEqual([p["type"] for p in sent], ["prompt_request"])
            self.assertEqual(tab.status, "ready")

        asyncio.run(exercise())


class PlaywrightPersistentWebChatTests(unittest.TestCase):
    def test_chatgpt_virtualized_turn_repeats_file_request_after_delayed_code(self) -> None:
        if importlib.util.find_spec("playwright") is None:
            self.skipTest("Playwright is not installed")

        async def exercise(root: Path) -> None:
            browser = BrowserSessionManager(media_dir=root, profile_dir=root / "profile")
            try:
                page = await browser._ensure_page(headless=True)
                await page.set_content("""
                    <main></main>
                    <form><textarea id="prompt-textarea"></textarea>
                    <button data-testid="send-button" type="submit">Send</button></form>
                """)
                request = '{"tool":"read_file","path":"public/domain.js","start_line":1,"end_line":240}'
                await page.evaluate("""request => {
                    window.events = [];
                    window.chrome = {runtime: {
                        onMessage: {addListener(fn) {window.receive = fn;}},
                        sendMessage(msg) {events.push(msg); return Promise.resolve();}
                    }};
                    const main = document.querySelector("main");
                    function turn(id, prompt, reply) {
                        const row = document.createElement("div");
                        row.setAttribute("data-talvt-turn-state", "complete");
                        row.innerHTML = '<div data-content-search-unit-key="' + id + ':0:user"></div>' +
                            '<div data-chatgpt-assistant-response><div data-response-body>' +
                            '<div data-markdown-text-style="assistant-message"></div></div></div>';
                        row.firstChild.textContent = prompt;
                        main.append(row);
                        const body = row.querySelector("[data-markdown-text-style]");
                        body.textContent = reply;
                        return body;
                    }
                    turn("a", "old prompt", request);
                    turn("b", "previous prompt", "previous answer");
                    document.querySelector("form").onsubmit = event => {
                        event.preventDefault();
                        const box = document.querySelector("textarea");
                        const prompt = box.value;
                        box.value = "";
                        main.firstChild.remove();
                        const body = turn("c", prompt, "JSON");
                        setTimeout(() => {
                            body.innerHTML = 'JSON<pre><code></code></pre>';
                            body.querySelector("code").textContent = request;
                        }, 3900);
                    };
                }""", request)
                await page.add_script_tag(path=ROOT / "extension" / "bridge_content.js")
                await page.evaluate("""adapter => receive({
                    type: "bridge_run_prompt", request_id: "repeat", adapter,
                    prompt: "[System Instructions] ALWAYS reply with exactly ONE valid JSON object",
                    timeout_ms: 12000,
                }, {}, () => {})""", DEFAULT_WEB_ADAPTERS["chatgpt"])
                await page.wait_for_function("() => events.some(e => e.type === 'prompt_done')", timeout=14000)
                events = await page.evaluate("events")
                self.assertEqual(events[-1]["content"], request)
                self.assertEqual([e["content"] for e in events if e["type"] == "prompt_delta"], [request])
            finally:
                await browser.close(include_persistent=True)

        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(exercise(Path(tmp)))

    def test_extension_uses_image_file_and_submits_a_turn_only_once(self) -> None:
        if importlib.util.find_spec("playwright") is None:
            self.skipTest("Playwright is not installed in the validation-only environment")

        async def exercise(root: Path) -> None:
            browser = BrowserSessionManager(media_dir=root, profile_dir=root / "profile")
            try:
                page = await browser._ensure_page(headless=True)
                await page.set_content("""
                    <style>textarea { display:block; width:240px; height:40px; }</style>
                    <div id="answers"><p class="reply">A prior answer</p></div>
                    <form><textarea id="prompt"></textarea>
                    <input id="image" type="file" accept="image/png" hidden>
                    <button type="button" id="send">Send</button></form>
                """)
                await page.evaluate("""() => {
                    window.listeners = [];
                    window.receive = (...args) => listeners.forEach(fn => fn(...args));
                    window.events = [];
                    window.submissions = [];
                    window.chrome = {
                      runtime: {
                        onMessage: {addListener(fn) { listeners.push(fn); }},
                        sendMessage(msg) { events.push(msg); return Promise.resolve(); }
                      },
                      storage: {
                        local: {get(_keys, cb) { cb({floatingWidgetEnabled: false}); }},
                        onChanged: {addListener() {}}
                      }
                    };
                    const textarea = document.getElementById('prompt');
                    const image = document.getElementById('image');
                    function submit() {
                      submissions.push({prompt: textarea.value, imageSize: image.files[0]?.size});
                      const answer = document.createElement('p');
                      answer.className = 'reply';
                      answer.textContent = 'An answer using the attachment';
                      document.getElementById('answers').append(answer);
                      setTimeout(() => { textarea.value = ''; }, 700);
                    }
                    document.getElementById('send').onclick = submit;
                    textarea.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') submit(); });
                }""")
                extension = ROOT / "extension"
                manifest = json.loads((extension / "manifest.json").read_text(encoding="utf-8"))
                scripts = manifest["content_scripts"][0]["js"]
                for _ in range(2):
                    for script in scripts:
                        await page.add_script_tag(path=extension / script)
                self.assertEqual(await page.evaluate("listeners.length"), 2)
                context = await page.evaluate("""() => {
                    let result;
                    receive({type: 'get_page_context'}, {}, ctx => { result = ctx; });
                    return result;
                }""")
                self.assertIn("A prior answer", context["page_text"])
                await page.evaluate("""() => receive({type: 'bridge_run_prompt', request_id: 'vision',
                    prompt: 'Inspect the screenshot', timeout_ms: 10000,
                    adapter: {input_selectors: ['#prompt'], send_selectors: ['#send'], response_selectors: ['.reply']},
                    attachment: {mime_type:'image/png', base64:'iVBORw0KGgo='}
                  }, {}, () => {})""")
                await page.wait_for_function("() => events.some(e => e.type === 'prompt_done')", timeout=10000)
                self.assertEqual(await page.evaluate("submissions"), [{"prompt": "Inspect the screenshot", "imageSize": 8}])
                events = await page.evaluate("events")
                self.assertEqual(events[-1]["content"], "An answer using the attachment")
                await page.evaluate("""() => {
                  receive({type: 'bridge_run_prompt', request_id: 'cancel', prompt: 'Do not submit',
                    adapter: {input_selectors: ['#prompt'], send_selectors: ['#send'], response_selectors: ['.reply']}
                  }, {}, () => {});
                  receive({type: 'bridge_cancel_prompt', request_id: 'cancel'}, {}, () => {});
                }""")
                await page.wait_for_function("() => document.querySelector('#prompt').value === ''", timeout=2500)
                self.assertEqual(len(await page.evaluate("submissions")), 1)
            finally:
                await browser.close(include_persistent=True)

        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(exercise(Path(tmp)))

    def test_extension_collects_virtualized_replies_and_reports_site_errors(self) -> None:
        if importlib.util.find_spec("playwright") is None:
            self.skipTest("Playwright is not installed")

        async def exercise(root: Path) -> None:
            browser = BrowserSessionManager(media_dir=root, profile_dir=root / "profile")
            try:
                page = await browser._ensure_page(headless=True)
                for name, markup, input_id, result_type in (
                    ("deepseek", '<textarea id="chat-input"></textarea><p class="ds-markdown">old</p>', "chat-input", "prompt_done"),
                    ("chatgpt", '<button type="button" aria-label="إيقاف الدردشة المؤقتة"></button>'
                     '<div id="prompt-textarea" contenteditable="true"> </div><div data-turn="assistant">old</div>',
                     "prompt-textarea", "prompt_done"),
                    ("chatgpt", '<div id="prompt-textarea" contenteditable="true"> </div>'
                     '<div data-chatgpt-assistant-response><div data-response-body>'
                     '<div data-markdown-text-style="assistant-message"><p>old</p></div></div></div>',
                     "prompt-textarea", "prompt_done"),
                    ("custom", '<textarea id="generic"></textarea><div data-message-role="assistant">old</div>', "generic", "prompt_done"),
                    ("chatgpt", '<div id="prompt-textarea" contenteditable="true"> </div>', "prompt-textarea", "prompt_error"),
                ):
                    await page.goto("about:blank")
                    await page.set_content('<main><input type="password" hidden><form>' + markup
                                           + '<button type="submit" data-testid="send-button">Send</button></form></main>')
                    await page.evaluate("""({ id, fail }) => {
                        const box = document.getElementById(id);
                        window.events = [];
                        window.chrome = {runtime: {
                          onMessage: {addListener(fn) {window.receive = fn;}},
                          sendMessage(message) {events.push(message); return Promise.resolve();}
                        }};
                        document.querySelector("form").onsubmit = (event) => {
                          event.preventDefault();
                          if (box.isContentEditable) box.textContent = ""; else box.value = "";
                          if (fail) {
                            const error = document.createElement("p");
                            error.setAttribute("role", "alert");
                            error.textContent = "Something went wrong";
                            document.querySelector("main").append(error);
                          } else {
                            document.querySelector("p, [data-turn], [data-message-role]").textContent = "new reply";
                          }
                        };
                    }""", {"id": input_id, "fail": result_type == "prompt_error"})
                    await page.add_script_tag(path=ROOT / "extension" / "bridge_content.js")
                    await page.evaluate("""adapter => receive({
                        type: "bridge_run_prompt", request_id: "fixture", adapter,
                        prompt: "Send an example", timeout_ms: 5500,
                    }, {}, () => {})""", DEFAULT_WEB_ADAPTERS[name])
                    await page.wait_for_function("type => events.some(event => event.type === type)",
                                                 arg=result_type, timeout=7000)
                    final = (await page.evaluate("events")).pop()
                    if result_type == "prompt_done":
                        self.assertEqual(final["content"], "new reply")
                    else:
                        self.assertIn("website showed an error", final["message"])
                        self.assertIn("[diag:", final["message"])
                        diag = final["diagnostics"]
                        self.assertEqual(diag["adapter_id"], name)
                        self.assertEqual(diag["reject_reason"], "site_error")
                        self.assertEqual(diag["stage"], "await_reply")
                        self.assertEqual(diag["submit_mode"], "button")
                        self.assertGreaterEqual(diag["probes"]["error"]["visible"], 1)
            finally:
                await browser.close(include_persistent=True)

        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(exercise(Path(tmp)))

    def test_read_response_entries_filters_visible_before_trailing_slice(self) -> None:
        if importlib.util.find_spec("playwright") is None:
            self.skipTest("Playwright is not installed")

        async def exercise(root: Path) -> None:
            browser = BrowserSessionManager(media_dir=root, profile_dir=root / "profile")
            try:
                page = await browser._ensure_page(headless=True)
                hidden_nodes = "".join(
                    f'<p class="reply" style="display:none">hidden {i}</p>' for i in range(30)
                )
                await page.set_content(
                    '<style>textarea { display:block; width:240px; height:40px; }</style>'
                    f'<div id="answers"><p class="reply">prior visible</p>{hidden_nodes}</div>'
                    '<form><textarea id="prompt"></textarea><button type="submit" id="send">Send</button></form>'
                )
                await page.evaluate("""() => {
                    window.events = [];
                    window.chrome = {runtime: {
                        onMessage: {addListener(fn) {window.receive = fn;}},
                        sendMessage(msg) {events.push(msg); return Promise.resolve();}
                    }};
                    document.querySelector("form").onsubmit = (ev) => {
                        ev.preventDefault();
                        document.getElementById("prompt").value = "";
                        const visible = document.createElement("p");
                        visible.className = "reply";
                        visible.textContent = "Visible reply before hidden nodes";
                        const firstHidden = document.querySelector("#answers p[style*='display:none']");
                        document.getElementById("answers").insertBefore(visible, firstHidden);
                    };
                }""")
                await page.add_script_tag(path=ROOT / "extension" / "bridge_content.js")
                await page.evaluate("""() => receive({
                    type: "bridge_run_prompt",
                    request_id: "hidden-trailing",
                    prompt: "Hello",
                    timeout_ms: 8000,
                    adapter: {
                        id: "custom",
                        input_selectors: ["#prompt"],
                        send_selectors: ["#send"],
                        response_selectors: [".reply"]
                    }
                }, {}, () => {})""")
                await page.wait_for_function("() => events.some(e => e.type === 'prompt_done')", timeout=10000)
                final = (await page.evaluate("events")).pop()
                self.assertEqual(final["content"], "Visible reply before hidden nodes")
            finally:
                await browser.close(include_persistent=True)

        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(exercise(Path(tmp)))

    def test_chatgpt_falls_back_to_response_selectors_when_user_stops_matching(self) -> None:
        if importlib.util.find_spec("playwright") is None:
            self.skipTest("Playwright is not installed")

        async def exercise(root: Path) -> None:
            browser = BrowserSessionManager(media_dir=root, profile_dir=root / "profile")
            try:
                page = await browser._ensure_page(headless=True)
                await page.set_content("""
                    <main>
                      <div data-talvt-turn-state="complete">
                        <div data-content-search-unit-key="a:0:user">Old question</div>
                        <div data-chatgpt-assistant-response>
                          <div data-response-body>
                            <div data-markdown-text-style="assistant-message">Old answer</div>
                          </div>
                        </div>
                      </div>
                    </main>
                    <form>
                      <textarea id="prompt-textarea"></textarea>
                      <button data-testid="send-button" type="submit">Send</button>
                    </form>
                """)
                await page.evaluate("""() => {
                    window.events = [];
                    window.chrome = {runtime: {
                        onMessage: {addListener(fn) {window.receive = fn;}},
                        sendMessage(msg) {events.push(msg); return Promise.resolve();}
                    }};
                    document.querySelector("form").onsubmit = (ev) => {
                        ev.preventDefault();
                        const box = document.getElementById("prompt-textarea");
                        box.value = "";
                        const reply = document.createElement("div");
                        reply.setAttribute("data-message-author-role", "assistant");
                        const md = document.createElement("div");
                        md.className = "markdown";
                        md.textContent = '{"tool": "done", "answer": "Fallback worked"}';
                        reply.appendChild(md);
                        document.querySelector("main").appendChild(reply);
                    };
                }""")
                await page.add_script_tag(path=ROOT / "extension" / "bridge_content.js")
                await page.evaluate("""adapter => receive({
                    type: "bridge_run_prompt",
                    request_id: "chatgpt-fallback",
                    adapter,
                    prompt: "ALWAYS reply with exactly ONE valid JSON object: Say hello",
                    timeout_ms: 8000,
                }, {}, () => {})""", DEFAULT_WEB_ADAPTERS["chatgpt"])
                await page.wait_for_function("() => events.some(e => e.type === 'prompt_done')", timeout=10000)
                final = (await page.evaluate("events")).pop()
                self.assertEqual(final["content"], '{"tool": "done", "answer": "Fallback worked"}')
            finally:
                await browser.close(include_persistent=True)

        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(exercise(Path(tmp)))

    def test_persistent_web_chat_streams_and_stops_on_human_gate(self) -> None:
        if importlib.util.find_spec("playwright") is None:
            self.skipTest("Playwright is not installed in the validation-only environment")

        class FakeChatServerHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def do_GET(self) -> None:
                if self.path.startswith("/login"):
                    html = (
                        b"<!doctype html><html><head><title>Sign in</title></head>"
                        b"<body><form><input type='password' /></form></body></html>"
                    )
                else:
                    html = (
                        b"<!doctype html><html><head><title>Mock Web AI</title></head><body>"
                        b"<div id='msgs'></div>"
                        b"<textarea id='chat-input'></textarea>"
                        b"<button id='send-btn' onclick=\"(() => {"
                        b"const msgs = document.getElementById('msgs');"
                        b"const val = document.getElementById('chat-input').value;"
                        b"const el = document.createElement('div');"
                        b"el.className = 'assistant-msg';"
                        b"msgs.appendChild(el);"
                        b"el.innerText = 'Reply: ';"
                        b"setTimeout(() => { el.innerText = 'Reply: ' + val; }, 80);"
                        b"})()\">Send</button>"
                        b"</body></html>"
                    )
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)

        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeChatServerHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()

        async def _exercise(tmp_dir: Path) -> None:
            mgr = BrowserSessionManager(media_dir=tmp_dir, profile_dir=tmp_dir / "profile")
            adapter = {
                **DEFAULT_WEB_ADAPTERS["custom"],
                "input_selectors": ["#chat-input"],
                "send_selectors": ["#send-btn"],
                "response_selectors": [".assistant-msg"],
                "stop_selectors": [],
            }
            try:
                # Reuse headless Playwright page as _persistent_page to exercise DOM logic without UI popup
                page = await mgr._ensure_page(headless=True)
                await page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded")
                mgr._persistent_page = page
                mgr._persistent_engine = "test-chromium"

                events: list[dict[str, object]] = []
                async for ev in mgr.prompt_persistent_chat(
                    prompt="Bridged Ping",
                    adapter=adapter,
                    timeout_s=15.0,
                    gate_detector=detect_human_gate,
                ):
                    events.append(ev)

                done_evs = [e for e in events if e["type"] == "done"]
                self.assertEqual(len(done_evs), 1, events)
                self.assertEqual(done_evs[0]["content"], "Reply: Bridged Ping")

                # Verify login page stops safely with needs_human_action
                await page.goto(f"http://127.0.0.1:{port}/login", wait_until="domcontentloaded")
                gate_events: list[dict[str, object]] = []
                async for ev in mgr.prompt_persistent_chat(
                    prompt="Should pause",
                    adapter=adapter,
                    timeout_s=5.0,
                    gate_detector=detect_human_gate,
                ):
                    gate_events.append(ev)
                self.assertEqual(gate_events[-1]["type"], "error")
                self.assertEqual(gate_events[-1]["code"], "needs_human_action")
            finally:
                mgr._persistent_page = None
                await mgr.close(include_persistent=True)

        try:
            with tempfile.TemporaryDirectory() as tmp:
                asyncio.run(_exercise(Path(tmp)))
        finally:
            server.shutdown()
            server.server_close()


class StudioApiWebBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        if importlib.util.find_spec("fastapi") is None or importlib.util.find_spec("httpx") is None:
            self.skipTest("FastAPI and httpx are not installed in the validation-only environment")

    def test_extension_ws_bridge_chat_companion_v1_and_webhook(self) -> None:
        from fastapi.testclient import TestClient

        webhook_hits: list[dict[str, object]] = []

        class WebhookReceiver(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                webhook_hits.append(
                    {
                        "sig": self.headers.get("X-SmartCore-Signature", ""),
                        "raw": raw,
                        "body": json.loads(raw.decode("utf-8")),
                    }
                )
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")

        wh_server = ThreadingHTTPServer(("127.0.0.1", 0), WebhookReceiver)
        wh_port = wh_server.server_address[1]
        threading.Thread(target=wh_server.serve_forever, daemon=True).start()

        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / ".env.example").write_text(
                    (ROOT / ".env.example").read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
                (root / "config.yaml").write_text(
                    (ROOT / "config.yaml").read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
                (root / "extension").mkdir()
                (root / "extension" / "manifest.json").write_text("{}", encoding="utf-8")

                app = studio_api.create_app(
                    project_root=root,
                    config_path=root / "config.yaml",
                    env_path=root / ".env",
                    chat_db_path=root / ".smartcore" / "chat.db",
                    stats_db_path=root / ".smartcore" / "stats.db",
                    media_db_path=root / ".smartcore" / "media.db",
                    settings_path=root / ".smartcore" / "settings.json",
                    bridge_config_path=root / ".smartcore" / "bridge_config.json",
                    dist_dir=root / "missing-dist",
                )

                with TestClient(app, client=("127.0.0.1", 12345), base_url="http://127.0.0.1") as client:
                    token_value = client.get("/api/session").json()["token"]
                    client.headers.update({"X-SmartCore-Studio-Token": token_value})
                    caps = client.get("/api/capabilities").json()
                    self.assertGreaterEqual(caps["phase"], 3)
                    self.assertTrue(any(m["id"] == "web_bridge" and m["status"] == "ready" for m in caps["modules"]))

                    status = client.get("/api/bridge/status").json()
                    token = status["pairing_token"]
                    self.assertTrue(token.startswith("scb_"))

                    wh_secret = "super-hook-secret"
                    upd = client.put(
                        "/api/bridge/settings",
                        json={
                            "webhook_url": f"http://127.0.0.1:{wh_port}/hook",
                            "webhook_secret": wh_secret,
                            "rate_limit_ms": 250,
                        },
                    )
                    self.assertEqual(upd.status_code, 200)

                    # Invalid extension origin without token must fail companion auth
                    bad_comp = client.post(
                        "/api/bridge/companion",
                        headers={"Origin": "chrome-extension://abcdefabcdefabcdefabcdefabcdefab"},
                        json={"prompt": "hi"},
                    )
                    self.assertEqual(bad_comp.status_code, 401)
                    # Unrelated local origin without token must also be rejected
                    local_comp = client.post(
                        "/api/bridge/companion",
                        headers={
                            "Origin": "http://localhost:3000",
                            "X-SmartCore-Studio-Token": "",
                        },
                        json={"prompt": "hi"},
                    )
                    self.assertEqual(local_comp.status_code, 403)

                    # Connect mock Chrome Extension WebSocket with valid pairing token
                    with client.websocket_connect(f"/api/bridge/ws?token={token}") as ws:
                        ws.send_json(
                            {
                                "type": "register_tabs",
                                "tabs": [
                                    {
                                        "tab_id": "99",
                                        "title": "DeepSeek Chat",
                                        "url": "https://chat.deepseek.com",
                                        "enabled": True,
                                    }
                                ],
                            }
                        )

                        # Pump extension replies in a worker thread while TestClient makes HTTP calls
                        stop_flag = threading.Event()
                        mode_holder = {"mode": "ok", "last_prompt": ""}

                        def _extension_responder() -> None:
                            while not stop_flag.is_set():
                                try:
                                    req = ws.receive_json()
                                except Exception:
                                    break
                                if req.get("type") != "prompt_request":
                                    continue
                                mode_holder["last_prompt"] = str(req.get("prompt") or "")
                                rid = req["request_id"]
                                if mode_holder["mode"] == "human_gate":
                                    ws.send_json(
                                        {
                                            "type": "prompt_needs_human",
                                            "request_id": rid,
                                            "message": "Verification check required in tab.",
                                        }
                                    )
                                    continue
                                if mode_holder["mode"] == "replace":
                                    ws.send_json({"type": "prompt_delta", "request_id": rid, "content": "JSON\nDraft "})
                                    ws.send_json({"type": "prompt_replace", "request_id": rid, "content": "Clean Replace Answer"})
                                    ws.send_json({"type": "prompt_done", "request_id": rid, "content": "Clean Replace Answer"})
                                    continue
                                ws.send_json({"type": "prompt_delta", "request_id": rid, "content": "DeepSeek "})
                                ws.send_json({"type": "prompt_delta", "request_id": rid, "content": "Web Answer"})
                                ws.send_json({"type": "prompt_done", "request_id": rid, "content": "DeepSeek Web Answer"})

                        # 1) Chat Studio message routed to bridge/ext:99
                        chat = client.post("/api/chats", json={"title": "Bridge Test"}).json()

                        # Run responder in thread only during HTTP calls (TestClient WS isn't thread-safe concurrently on receive without careful ordering),
                        # OR trigger responder step-by-step via TestClient! Wait: let's test synchronous-order or background thread carefully:
                        # In Starlette TestClient, portal executes ASGI while send/receive can wait on Portal. Using one thread works cleanly if started cleanly.
                        worker = threading.Thread(target=_extension_responder, daemon=True)
                        worker.start()

                        health = client.get("/api/health").json()
                        self.assertIn("bridge/ext:99", health["models"])
                        self.assertIn("bridge/auto", health["bridge_models"])

                        chat_res = client.post(
                            f"/api/chats/{chat['id']}/messages",
                            json={
                                "content": "Explain SmartCore Bridge",
                                "model": "bridge/ext:99",
                                "stream": False,
                            },
                        )
                        self.assertEqual(chat_res.status_code, 200, chat_res.text)
                        assistant_msg = chat_res.json()["assistant_message"]
                        self.assertEqual(assistant_msg["content"], "DeepSeek Web Answer")
                        self.assertEqual(assistant_msg["provider"], "web_bridge")
                        self.assertEqual(assistant_msg["key_label"], "ext:99")

                        # 2) OpenAI /v1/chat/completions via Bridge
                        master_val = client.get("/api/keys").json()["master_key"]["value"]
                        v1_models = client.get(
                            "/v1/models",
                            headers={"Authorization": f"Bearer {master_val}"},
                        ).json()
                        model_ids = [item["id"] for item in v1_models["data"]]
                        self.assertIn("bridge/auto", model_ids)

                        v1_reply = client.post(
                            "/v1/chat/completions",
                            headers={"Authorization": f"Bearer {master_val}"},
                            json={
                                "model": "bridge/auto",
                                "messages": [{"role": "user", "content": "Hello from Cursor"}],
                            },
                        )
                        self.assertEqual(v1_reply.status_code, 200, v1_reply.text)
                        self.assertEqual(
                            v1_reply.json()["choices"][0]["message"]["content"],
                            "DeepSeek Web Answer",
                        )

                        # 3) Side Panel Companion endpoint + Chat history sync
                        comp_res = client.post(
                            "/api/bridge/companion",
                            headers={"X-SmartCore-Bridge-Token": token},
                            json={
                                "mode": "summarize",
                                "page_title": "Docs Page",
                                "page_url": "https://example.com/docs",
                                "page_text": "SmartCore bridges web AI tabs locally.",
                                "model": "bridge/auto",
                                "save_to_chat": True,
                                "stream": False,
                            },
                        )
                        self.assertEqual(comp_res.status_code, 200, comp_res.text)
                        self.assertEqual(comp_res.json()["content"], "DeepSeek Web Answer")
                        self.assertTrue(comp_res.json()["conversation_id"])

                        trans_res = client.post(
                            "/api/bridge/companion",
                            headers={"X-SmartCore-Bridge-Token": token},
                            json={
                                "mode": "translate_ar",
                                "selection": "Selected English snippet",
                                "page_title": "Docs Page",
                                "page_url": "https://example.com/docs",
                                "model": "bridge/auto",
                                "save_to_chat": False,
                                "stream": False,
                            },
                        )
                        self.assertEqual(trans_res.status_code, 200, trans_res.text)
                        self.assertIn("Arabic", mode_holder["last_prompt"])
                        self.assertIn("Selected English snippet", mode_holder["last_prompt"])

                        # 4) Verify Outbound Webhook received HMAC-signed chat.completed events
                        self.assertGreaterEqual(len(webhook_hits), 1)
                        last_hit = webhook_hits[-1]
                        self.assertEqual(last_hit["body"]["event"], "chat.completed")
                        expected_sig = "sha256=" + hmac.new(
                            wh_secret.encode("utf-8"),
                            last_hit["raw"],  # type: ignore[arg-type]
                            hashlib.sha256,
                        ).hexdigest()
                        self.assertEqual(last_hit["sig"], expected_sig)

                        # 4b) Verify prompt_replace cleans up final reply & OpenAI SSE stream
                        mode_holder["mode"] = "replace"
                        rep_res = client.post(
                            f"/api/chats/{chat['id']}/messages",
                            json={"content": "Test replace", "model": "bridge/auto", "stream": False},
                        )
                        self.assertEqual(rep_res.status_code, 200, rep_res.text)
                        self.assertEqual(
                            rep_res.json()["assistant_message"]["content"],
                            "Clean Replace Answer",
                        )
                        sse_res = client.post(
                            "/v1/chat/completions",
                            headers={"Authorization": f"Bearer {master_val}"},
                            json={
                                "model": "bridge/auto",
                                "messages": [{"role": "user", "content": "Stream replace"}],
                                "stream": True,
                            },
                        )
                        self.assertEqual(sse_res.status_code, 200, sse_res.text)
                        self.assertIn("Clean Replace Answer", sse_res.text)

                        # 5) Human-gate pauses cleanly and reports 502 without bypassing
                        mode_holder["mode"] = "human_gate"
                        blocked_res = client.post(
                            "/api/bridge/test",
                            json={"target_model": "bridge/auto", "prompt": "hi"},
                        )
                        self.assertEqual(blocked_res.status_code, 502)
                        self.assertIn("Verification check", blocked_res.json()["detail"])

                        stop_flag.set()
                        ws.close()
        finally:
            wh_server.shutdown()
            wh_server.server_close()


if __name__ == "__main__":
    unittest.main()
