from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from agent_loop import (  # noqa: E402
    AgentTurnState,
    _create_pinned_ip_backend,
    run_browser_research_step,
)
from agent_protocol import BROWSER_RESEARCH_TOOLS, TOOL_JSON_FORMAT_RULE  # noqa: E402
from browser_agent import run_ai_browser_task  # noqa: E402
from browser_paths import (  # noqa: E402
    avalidate_agent_browser_url,
    validate_agent_browser_url,
    validate_browser_url,
)
from browser_session import BrowserSessionManager  # noqa: E402
from computer_agent import ComputerUseManager, run_computer_chat_turn  # noqa: E402
from mcp_agent import McpTurnContext, run_mcp_chat_turn  # noqa: E402
from mcp_client import McpManager, McpTool  # noqa: E402
from skills import SkillRegistry  # noqa: E402
from workspace_agent import WorkspaceManager, run_workspace_chat_turn  # noqa: E402

HAS_FASTAPI = importlib.util.find_spec("fastapi") is not None
HAS_HTTPX = importlib.util.find_spec("httpx") is not None
HAS_PLAYWRIGHT = importlib.util.find_spec("playwright") is not None


def _fake_public_dns(*_args: Any, **_kwargs: Any) -> list[Any]:
    return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", 443))]


class BrowserSsrfAndResearchTests(unittest.TestCase):
    def test_validate_agent_browser_url_blocks_ssrf_parser_bypasses_and_preserves_manual_url(self) -> None:
        # Manual BrowserView validator must preserve test_phase2 local dev behavior...
        self.assertEqual(validate_browser_url("localhost:3000/app"), "https://localhost:3000/app")
        self.assertEqual(
            validate_browser_url("http://127.0.0.1:8000/test"),
            "http://127.0.0.1:8000/test",
        )
        # ...while rejecting backslash authority confusion & control characters.
        for bad_manual in (
            "http://169.254.169.254\\@example.com",
            "http://127.0.0.1:4010\\@example.com",
            "https://example.com/\nfoo",
            "https://example.com\t",
        ):
            with self.subTest(bad_manual=bad_manual):
                with self.assertRaises(ValueError):
                    validate_browser_url(bad_manual)

        blocked_urls = (
            "",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "http://localhost:4010/api/session",
            "localhost:3000/app",
            "http://sub.localhost/secret",
            "http://127.0.0.1:4010/api/session",
            "http://127.255.0.1/",
            "http://0x7f000001/",
            "http://2130706433/",
            "http://0177.0.0.1/",
            "http://127.1/",
            "http://0/",
            "http://0x7f.0.0.1/",
            "http://127.0.0.999/",
            "http://[::1]:4010/api/session",
            "http://[::ffff:127.0.0.1]:4010/",
            "http://[::7f00:1]/",
            "http://[64:ff9b::127.0.0.1]/",
            "http://[64:ff9b:1::127.0.0.1]/",
            "http://[2002:7f00:1::]/",
            "http://[2001:0000:4136:e378:8000:63bf:80ff:fffe]/",
            "http://0.0.0.0:4010/",
            "http://[::]/",
            "http://10.0.0.1/internal",
            "http://172.16.0.1/admin",
            "http://192.168.1.1/router",
            "http://169.254.169.254/latest/meta-data/",
            "http://[fe80::1]/",
            "http://[fc00::1]/",
            "http://224.0.0.1/",
            "http://[ff02::1]/",
            "http://240.0.0.1/",
            "http://metadata.google.internal/",
            "http://service.internal/",
            "http://printer.local/",
            "http://127.0.0.1:4010\\@example.com",
            "http://169.254.169.254\\@example.com",
            "http://user:pass@example.com/",
            "https://example.com/\nfoo",
            "https://example.com/\tfoo",
            "https://example.com\n",
        )
        # Non-canonical IPv4 & parser-bypass URLs must be rejected BEFORE any socket.getaddrinfo call.
        with patch("browser_paths.socket.getaddrinfo", side_effect=AssertionError("DNS must not run for blocked literals")):
            for bad in blocked_urls:
                with self.subTest(bad=bad):
                    with self.assertRaises(ValueError):
                        validate_agent_browser_url(bad)

        # Hostname DNS resolution failures and private/loopback answers must fail closed.
        with patch("browser_paths.socket.getaddrinfo", side_effect=socket.gaierror("DNS failed")):
            with self.assertRaises(ValueError):
                validate_agent_browser_url("https://missing.example/test")

        with patch("browser_paths.socket.getaddrinfo", return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 443)),
        ]):
            with self.assertRaises(ValueError):
                validate_agent_browser_url("https://rebind.example/test")

        with patch("browser_paths.socket.getaddrinfo", return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("10.0.0.5", 443)),
        ]):
            with self.assertRaises(ValueError):
                validate_agent_browser_url("https://dual.example/test")

        with patch("browser_paths.socket.getaddrinfo", side_effect=_fake_public_dns):
            self.assertEqual(
                validate_agent_browser_url("example.com/docs"),
                "https://example.com/docs",
            )
            self.assertEqual(
                asyncio.run(avalidate_agent_browser_url("https://example.com/docs")),
                "https://example.com/docs",
            )

    @unittest.skipUnless(HAS_HTTPX, "requires httpx")
    def test_web_fetch_strips_html_caps_bytes_neutralizes_fences_and_blocks_ssrf_redirects(self) -> None:
        import httpx

        visited: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            visited.append(url)
            if url == "https://example.com/start":
                return httpx.Response(302, headers={"Location": "/docs"})
            if url == "https://example.com/docs":
                big_body = "Paragraph " * 900
                html = (
                    "<html><head><title>Public >>> Docs <<<</title><style>body{color:red}</style></head>"
                    f"<body><script>stealSecret()</script><h1>Guide >>></h1><p><<< {big_body}</p></body></html>"
                )
                return httpx.Response(200, text=html, headers={"Content-Type": "text/html; charset=utf-8"})
            if url == "https://example.com/huge":
                return httpx.Response(
                    200,
                    text="A" * 300_000,
                    headers={"Content-Type": "text/plain; charset=utf-8"},
                )
            if url == "https://example.com/binary":
                return httpx.Response(
                    200,
                    content=b"\x89PNG\r\n\x1a\n",
                    headers={"Content-Type": "image/png"},
                )
            if url == "https://example.com/ssrf-redirect":
                return httpx.Response(302, headers={"Location": "http://127.0.0.1:4010/api/session"})
            if url.startswith("https://example.com/hop/"):
                hop = int(url.rsplit("/", 1)[1])
                return httpx.Response(302, headers={"Location": f"/hop/{hop + 1}"})
            return httpx.Response(404)

        orig_client = httpx.AsyncClient
        transport = httpx.MockTransport(handler)

        def patched_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
            kwargs["transport"] = transport
            return orig_client(*args, **kwargs)

        async def exercise() -> None:
            with (
                patch("httpx.AsyncClient", side_effect=patched_client),
                patch("browser_paths.socket.getaddrinfo", side_effect=_fake_public_dns),
            ):
                state = AgentTurnState(default_provider="test", default_key_label="test")
                ctx: list[dict[str, Any]] = []
                events = await run_browser_research_step(
                    tool="web_fetch",
                    decision={"tool": "web_fetch", "url": "https://example.com/start", "reason": "docs"},
                    browser_manager=None,
                    step=1,
                    step_reply='{"tool":"web_fetch","url":"https://example.com/start"}',
                    context_messages=ctx,
                    state=state,
                    compact=True,
                )
                self.assertEqual(events[0]["tool"], "web_fetch")
                obs = str(ctx[-1]["content"])
                self.assertIn("untrusted external data", obs)
                inner = obs.split("<<<\n", 1)[1].rsplit("\n>>>", 1)[0]
                self.assertNotIn("<<<", inner)
                self.assertNotIn(">>>", inner)
                self.assertIn("Title: Public > > > Docs < < <", inner)
                self.assertIn("Guide > > >", inner)
                self.assertNotIn("stealSecret", obs)
                self.assertNotIn("color:red", obs)
                self.assertLess(len(obs), 2700)

                # Payloads > 256 KiB are byte-capped and character-capped cleanly.
                ctx_huge: list[dict[str, Any]] = []
                await run_browser_research_step(
                    tool="web_fetch",
                    decision={"tool": "web_fetch", "url": "https://example.com/huge"},
                    browser_manager=None,
                    step=2,
                    step_reply="{}",
                    context_messages=ctx_huge,
                    state=state,
                    compact=False,
                )
                huge_inner = str(ctx_huge[-1]["content"]).split("<<<\n", 1)[1].rsplit("\n>>>", 1)[0]
                self.assertTrue(huge_inner.endswith("...[truncated]"))
                self.assertLessEqual(len(huge_inner), 6020)

                # Non-text Content-Type is rejected cleanly.
                ctx_bin: list[dict[str, Any]] = []
                await run_browser_research_step(
                    tool="web_fetch",
                    decision={"tool": "web_fetch", "url": "https://example.com/binary"},
                    browser_manager=None,
                    step=3,
                    step_reply="{}",
                    context_messages=ctx_bin,
                    state=state,
                )
                self.assertIn("Unsupported non-text content-type", str(ctx_bin[-1]["content"]))

                # SSRF redirect target must be blocked without making any request to 127.0.0.1.
                ctx_ssrf: list[dict[str, Any]] = []
                await run_browser_research_step(
                    tool="web_fetch",
                    decision={"tool": "web_fetch", "url": "https://example.com/ssrf-redirect"},
                    browser_manager=None,
                    step=4,
                    step_reply="{}",
                    context_messages=ctx_ssrf,
                    state=state,
                    compact=False,
                )
                self.assertIn("Tool error (web_fetch):", str(ctx_ssrf[-1]["content"]))
                self.assertFalse(any("127.0.0.1" in u for u in visited))

                # Redirect loops beyond 5 hops must stop cleanly.
                ctx_loop: list[dict[str, Any]] = []
                await run_browser_research_step(
                    tool="web_fetch",
                    decision={"tool": "web_fetch", "url": "https://example.com/hop/0"},
                    browser_manager=None,
                    step=5,
                    step_reply="{}",
                    context_messages=ctx_loop,
                    state=state,
                    compact=False,
                )
                self.assertIn("redirect", str(ctx_loop[-1]["content"]).lower())

        asyncio.run(exercise())

    @unittest.skipUnless(HAS_HTTPX, "requires httpx")
    def test_web_fetch_pins_validated_public_ip_to_prevent_dns_rebinding_toctou(self) -> None:
        import httpcore

        dialed_hosts: list[str] = []

        class FakeStream:
            def __init__(self, peer_ip: str, raw_http: bytes = b"") -> None:
                self._peer_ip = peer_ip
                self._chunks = [raw_http] if raw_http else []
                self.closed = False

            def get_extra_info(self, name: str) -> Any:
                if name == "peername":
                    return (self._peer_ip, 80)
                return None

            async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
                if not self._chunks:
                    return b""
                chunk = self._chunks.pop(0)
                if len(chunk) > max_bytes:
                    self._chunks.insert(0, chunk[max_bytes:])
                    return chunk[:max_bytes]
                return chunk

            async def write(self, buffer: bytes, timeout: float | None = None) -> None:
                return None

            async def aclose(self) -> None:
                self.closed = True

        async def exercise() -> None:
            # 1) Direct unit check on _PinnedIpBackend: rejects unpinned hosts & private peer sockets.
            backend = _create_pinned_ip_backend({"rebind.example": ("93.184.216.34",)})
            with self.assertRaises(httpcore.ConnectError):
                await backend.connect_tcp("unvalidated.example", 80)

            bad_peer_stream = FakeStream("127.0.0.1")
            with patch("httpcore.AnyIOBackend.connect_tcp", new=AsyncMock(return_value=bad_peer_stream)):
                with self.assertRaises(httpcore.ConnectError):
                    await backend.connect_tcp("rebind.example", 80)
            self.assertTrue(bad_peer_stream.closed)

            # 2) End-to-end web_fetch connects strictly to the pinned public IP from the single DNS lookup,
            #    ignoring any subsequent DNS change to 127.0.0.1.
            raw_resp = (
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: text/plain\r\n"
                b"Content-Length: 9\r\n"
                b"Connection: close\r\n\r\n"
                b"Pinned OK"
            )

            async def fake_connect_tcp(self_backend: Any, host: str, port: int, **_kw: Any) -> FakeStream:
                dialed_hosts.append(host)
                return FakeStream(host, raw_resp)

            dns_responses = iter([
                [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", 80))],
                [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 80))],  # Would rebind if called again!
            ])
            state = AgentTurnState(default_provider="test", default_key_label="test")
            ctx: list[dict[str, Any]] = []
            with (
                patch("browser_paths.socket.getaddrinfo", side_effect=lambda *_a, **_kw: next(dns_responses)),
                patch("httpcore.AnyIOBackend.connect_tcp", new=fake_connect_tcp),
            ):
                await run_browser_research_step(
                    tool="web_fetch",
                    decision={"tool": "web_fetch", "url": "http://rebind.example/page"},
                    browser_manager=None,
                    step=1,
                    step_reply="{}",
                    context_messages=ctx,
                    state=state,
                )
            self.assertEqual(dialed_hosts, ["93.184.216.34"])
            self.assertIn("Pinned OK", str(ctx[-1]["content"]))

        asyncio.run(exercise())

    def test_browser_open_click_fill_and_browser_task_block_post_action_and_stale_ssrf(self) -> None:
        async def exercise() -> None:
            state = AgentTurnState(default_provider="test", default_key_label="test")

            # 1) Pre-navigation SSRF URL blocked before calling browser_manager.navigate.
            mock_browser = MagicMock()
            mock_browser.navigate = AsyncMock()
            ctx1: list[dict[str, Any]] = []
            await run_browser_research_step(
                tool="browser_open",
                decision={"tool": "browser_open", "url": "http://127.0.0.1:4010/api/session"},
                browser_manager=mock_browser,
                step=1,
                step_reply="{}",
                context_messages=ctx1,
                state=state,
            )
            mock_browser.navigate.assert_not_awaited()
            self.assertIn("Tool error (browser_open):", str(ctx1[-1]["content"]))

            # 2) Missing Playwright RuntimeError is handled as a tool error observation, not a stream crash.
            broken_browser = MagicMock()
            broken_browser.navigate = AsyncMock(side_effect=RuntimeError("Playwright is not installed."))
            ctx2: list[dict[str, Any]] = []
            with patch("browser_paths.socket.getaddrinfo", side_effect=_fake_public_dns):
                await run_browser_research_step(
                    tool="browser_open",
                    decision={"tool": "browser_open", "url": "https://example.com"},
                    browser_manager=broken_browser,
                    step=2,
                    step_reply="{}",
                    context_messages=ctx2,
                    state=state,
                )
            self.assertIn("Tool error (browser_open): Playwright is not installed.", str(ctx2[-1]["content"]))

            # 3) Post-navigation redirect / click / fill landing on 127.0.0.1:4010 must be blocked
            #    BEFORE text_excerpt or links enter context_messages!
            redirect_browser = MagicMock()
            redirect_browser.status.return_value = {"url": "https://example.com"}
            redirect_browser.navigate = AsyncMock(return_value={
                "url": "http://127.0.0.1:4010/api/session",
                "title": "Secret",
                "text_excerpt": "LEAKED_TOKEN_SECRET",
                "links": [{"text": "leak", "href": "http://127.0.0.1:4010/secret"}],
            })
            redirect_browser.click = AsyncMock(return_value={
                "url": "http://127.0.0.1:4010/api/session",
                "title": "Secret",
                "text_excerpt": "LEAKED_CLICK_SECRET",
                "links": [],
            })
            redirect_browser.fill = AsyncMock(return_value={
                "url": "http://127.0.0.1:4010/api/session",
                "title": "Secret",
                "text_excerpt": "LEAKED_FILL_SECRET",
                "links": [],
            })
            with patch("browser_paths.socket.getaddrinfo", side_effect=_fake_public_dns):
                for tool_name, decision in (
                    ("browser_open", {"tool": "browser_open", "url": "https://example.com/go"}),
                    ("click", {"tool": "click", "selector": "#secret-link"}),
                    ("fill", {"tool": "fill", "selector": "#q", "value": "x", "submit": True}),
                ):
                    ctx_post: list[dict[str, Any]] = []
                    await run_browser_research_step(
                        tool=tool_name,
                        decision=decision,
                        browser_manager=redirect_browser,
                        step=3,
                        step_reply="{}",
                        context_messages=ctx_post,
                        state=state,
                    )
                    obs = str(ctx_post[-1]["content"])
                    self.assertIn(f"Tool error ({tool_name}):", obs)
                    self.assertNotIn("LEAKED_", obs)

            # 4) Stale local BrowserView page in status() blocks click/fill before executing action.
            stale_browser = MagicMock()
            stale_browser.status.return_value = {"url": "http://127.0.0.1:4010/api/session"}
            stale_browser.click = AsyncMock()
            stale_browser.fill = AsyncMock()
            for tool_name, decision in (
                ("click", {"tool": "click", "selector": "#btn"}),
                ("fill", {"tool": "fill", "selector": "#q", "value": "x"}),
            ):
                ctx_stale: list[dict[str, Any]] = []
                await run_browser_research_step(
                    tool=tool_name,
                    decision=decision,
                    browser_manager=stale_browser,
                    step=4,
                    step_reply="{}",
                    context_messages=ctx_stale,
                    state=state,
                )
                self.assertIn(f"Tool error ({tool_name}):", str(ctx_stale[-1]["content"]))
            stale_browser.click.assert_not_awaited()
            stale_browser.fill.assert_not_awaited()

            # 5) run_ai_browser_task(..., restrict_agent_urls=True) blocks stale status(), post-nav redirect,
            #    and post-click redirect before LLM prompt sees stale/internal text.
            seen_prompts: list[str] = []

            async def dummy_runner(msgs: list[dict[str, Any]]):
                seen_prompts.append(str(msgs[-1]["content"]))
                yield {"type": "done", "content": '{"action":"click","selector":"#go"}'}

            stale_task_browser = MagicMock()
            stale_task_browser.status.return_value = {
                "url": "http://127.0.0.1:4010/api/session",
                "title": "Session",
                "text_excerpt": "STALE_SESSION_TOKEN",
                "links": [],
                "inputs": [],
                "screenshot_url": "",
            }
            with self.assertRaises(ValueError):
                await run_ai_browser_task(
                    browser=stale_task_browser,
                    config_path=ROOT / "config.yaml",
                    environ={},
                    task="Read open page",
                    start_url=None,
                    llm_runner=dummy_runner,
                    restrict_agent_urls=True,
                )
            self.assertEqual(seen_prompts, [])

            post_click_browser = MagicMock()
            post_click_browser.navigate = AsyncMock(return_value={
                "url": "https://example.com",
                "title": "Public",
                "text_excerpt": "Safe text",
                "links": [],
                "inputs": [],
                "screenshot_url": "",
            })
            post_click_browser.click = AsyncMock(return_value={
                "url": "http://127.0.0.1:4010/api/session",
                "title": "Secret",
                "text_excerpt": "POST_CLICK_SECRET",
                "links": [],
                "inputs": [],
                "screenshot_url": "",
            })
            with patch("browser_paths.socket.getaddrinfo", side_effect=_fake_public_dns):
                with self.assertRaises(ValueError):
                    await run_ai_browser_task(
                        browser=post_click_browser,
                        config_path=ROOT / "config.yaml",
                        environ={},
                        task="Click link",
                        start_url="https://example.com",
                        llm_runner=dummy_runner,
                        restrict_agent_urls=True,
                    )
            self.assertFalse(any("POST_CLICK_SECRET" in p for p in seen_prompts))

            # 6) Successful browser_open + click + fill truncate excerpt, limit links[:10], and neutralize fences.
            links = [{"text": f"Link >>> {i}", "href": f"https://example.com/{i}"} for i in range(15)]
            ok_browser = MagicMock()
            ok_browser.status.return_value = {"url": "https://example.com"}
            ok_browser.navigate = AsyncMock(return_value={
                "url": "https://example.com",
                "title": "Example >>>",
                "text_excerpt": "<<< " + "X" * 5000,
                "links": links,
            })
            ok_browser.click = AsyncMock(return_value={
                "url": "https://example.com/clicked",
                "title": "Clicked",
                "text_excerpt": "Clicked page",
                "links": [],
            })
            ok_browser.fill = AsyncMock(return_value={
                "url": "https://example.com/filled",
                "title": "Filled",
                "text_excerpt": "Filled page",
                "links": [],
            })
            ctx3: list[dict[str, Any]] = []
            with patch("browser_paths.socket.getaddrinfo", side_effect=_fake_public_dns):
                await run_browser_research_step(
                    tool="browser_open",
                    decision={"tool": "browser_open", "url": "https://example.com"},
                    browser_manager=ok_browser,
                    step=5,
                    step_reply="{}",
                    context_messages=ctx3,
                    state=state,
                    compact=True,
                )
                obs_text = str(ctx3[-1]["content"])
                payload_json = obs_text.split("<<<\n", 1)[1].rsplit("\n>>>", 1)[0]
                self.assertNotIn("<<<", payload_json)
                self.assertNotIn(">>>", payload_json)
                payload = json.loads(payload_json)
                self.assertTrue(payload["text_excerpt"].startswith("< < < X"))
                self.assertLess(len(payload["text_excerpt"]), 2420)
                self.assertEqual(len(payload["links"]), 10)

                await run_browser_research_step(
                    tool="click",
                    decision={"tool": "click", "selector": "#go"},
                    browser_manager=ok_browser,
                    step=6,
                    step_reply="{}",
                    context_messages=ctx3,
                    state=state,
                )
                ok_browser.click.assert_awaited_once_with("#go")
                await run_browser_research_step(
                    tool="fill",
                    decision={"tool": "fill", "selector": "#q", "value": "docs", "submit": True},
                    browser_manager=ok_browser,
                    step=7,
                    step_reply="{}",
                    context_messages=ctx3,
                    state=state,
                )
                ok_browser.fill.assert_awaited_once_with("#q", "docs", submit=True)

        asyncio.run(exercise())

    def test_playwright_wire_route_handler_and_isolated_agent_context(self) -> None:
        async def exercise_route_handler() -> None:
            mgr = BrowserSessionManager()
            # 1) Multi-hop 302 redirect ending at 127.0.0.1:4010 must abort before fetching 127.0.0.1.
            fetched_urls: list[str] = []

            class FakeResp:
                def __init__(self, status: int, headers: dict[str, str]) -> None:
                    self.status = status
                    self.headers = headers

            async def fake_fetch(*, url: str, **_kw: Any) -> FakeResp:
                fetched_urls.append(url)
                if url == "https://example.com/r1":
                    return FakeResp(302, {"location": "/r2"})
                return FakeResp(302, {"location": "http://127.0.0.1:4010/api/session"})

            route = MagicMock()
            route.fetch = AsyncMock(side_effect=fake_fetch)
            route.abort = AsyncMock()
            route.fulfill = AsyncMock()
            req = MagicMock()
            req.url = "https://example.com/r1"
            req.method = "GET"
            req.post_data_buffer = None
            req.is_navigation_request.return_value = True

            with patch("browser_paths.socket.getaddrinfo", side_effect=_fake_public_dns):
                await mgr._handle_restricted_route(route, req)
            route.abort.assert_awaited_once_with("accessdenied")
            route.fulfill.assert_not_awaited()
            self.assertEqual(fetched_urls, ["https://example.com/r1", "https://example.com/r2"])
            self.assertTrue(mgr._blocked_nav_error)

            # 2) Non-HTTP navigation (file:// / data:) is aborted immediately.
            for bad_nav in ("file:///etc/passwd", "data:text/html,<script>alert(1)</script>"):
                r2 = MagicMock()
                r2.abort = AsyncMock()
                r2.fetch = AsyncMock()
                req2 = MagicMock()
                req2.url = bad_nav
                req2.is_navigation_request.return_value = True
                await mgr._handle_restricted_route(r2, req2)
                r2.abort.assert_awaited_once_with("accessdenied")
                r2.fetch.assert_not_awaited()

        asyncio.run(exercise_route_handler())

        if not HAS_PLAYWRIGHT:
            self.skipTest("Playwright is not installed")

        # Live Playwright isolation check: manual BrowserView tab cannot leak into restricted agent turn.
        hits: list[str] = []

        class SecretHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def do_GET(self) -> None:
                hits.append(self.path)
                body = b"<html><title>Local Secret</title><body><button id='b'>Secret</button></body></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), SecretHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()

        async def exercise_live(snap_dir: Path) -> None:
            mgr = BrowserSessionManager(media_dir=snap_dir)
            try:
                manual = await mgr.navigate(f"http://127.0.0.1:{port}/local", headless=True)
                self.assertEqual(manual["title"], "Local Secret")
                self.assertEqual(mgr.status(restrict_agent_urls=True)["url"], "")
                with self.assertRaises(ValueError):
                    await mgr.click("#b", restrict_agent_urls=True)
                hits.clear()
                with self.assertRaises(ValueError):
                    await mgr.navigate(f"http://127.0.0.1:{port}/secret", headless=True, restrict_agent_urls=True)
                self.assertEqual(hits, [])
            finally:
                await mgr.close()

        try:
            with tempfile.TemporaryDirectory() as tmp:
                asyncio.run(exercise_live(Path(tmp)))
        finally:
            server.shutdown()
            server.server_close()

    def test_compact_workspace_omits_browser_tools_unless_use_browser_enabled(self) -> None:
        self.assertEqual(BROWSER_RESEARCH_TOOLS, ("web_fetch", "browser_open"))
        self.assertIn("```json", TOOL_JSON_FORMAT_RULE)

        async def run_one(root: Path, *, use_browser: bool) -> str:
            seen_system: list[str] = []

            async def runner(messages: list[dict[str, Any]]):
                seen_system.append(str(messages[0]["content"]))
                yield {"type": "done", "content": '{"tool":"done","answer":"ok"}'}

            _ = [ev async for ev in run_workspace_chat_turn(
                workspace_manager=WorkspaceManager(root / "ws.json"),
                workspace_root=root,
                conversation_id="c1",
                history=[{"role": "user", "content": "check"}],
                allow_mutations=False,
                llm_runner=runner,
                compact=True,
                use_browser=use_browser,
            )]
            return seen_system[0]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "a.txt").write_text("hi", encoding="utf-8")
            without_browser = asyncio.run(run_one(root, use_browser=False))
            with_browser = asyncio.run(run_one(root, use_browser=True))

        self.assertNotIn("web_fetch", without_browser)
        self.assertNotIn("browser_open", without_browser)
        self.assertIn("web_fetch", with_browser)
        self.assertIn("browser_open", with_browser)


class ComposedAgentExecutionTests(unittest.TestCase):
    @unittest.skipUnless(HAS_HTTPX, "requires httpx")
    def test_workspace_computer_and_mcp_compose_with_browser_research(self) -> None:
        import httpx

        orig_client = httpx.AsyncClient
        transport = httpx.MockTransport(
            lambda req: httpx.Response(200, text="<h1>Remote Spec</h1><p>Use v2 API</p>", headers={"content-type": "text/html"})
        )

        def patched_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
            kwargs["transport"] = transport
            return orig_client(*args, **kwargs)

        async def exercise(tmp_dir: Path) -> None:
            ws = tmp_dir / "repo"
            ws.mkdir()
            (ws / "spec.txt").write_text("Local spec v1", encoding="utf-8")

            with (
                patch("httpx.AsyncClient", side_effect=patched_client),
                patch("browser_paths.socket.getaddrinfo", side_effect=_fake_public_dns),
                patch("computer_agent.get_system_info", return_value={"hostname": "devpc", "os": "Windows", "os_release": "11", "cpu_count": 8}),
            ):
                # 1) Workspace + use_browser
                ws_replies = iter([
                    '{"tool":"read_file","path":"spec.txt"}',
                    '{"tool":"web_fetch","url":"https://example.com/spec"}',
                    '{"tool":"done","answer":"Local v1 vs Remote v2"}',
                ])
                ws_seen: list[list[dict[str, Any]]] = []

                async def ws_runner(msgs: list[dict[str, Any]]):
                    ws_seen.append([dict(m) for m in msgs])
                    yield {"type": "meta", "model_used": "m1", "provider": "p1", "key_label": "k1", "is_fallback": False}
                    yield {"type": "done", "content": next(ws_replies)}

                ws_events = [ev async for ev in run_workspace_chat_turn(
                    workspace_manager=WorkspaceManager(tmp_dir / "ws.json"),
                    workspace_root=ws.resolve(),
                    conversation_id="c-ws",
                    history=[{"role": "user", "content": "Compare local and web spec"}],
                    allow_mutations=False,
                    llm_runner=ws_runner,
                    use_browser=True,
                )]
                self.assertEqual(ws_events[0], {"type": "workspace_status", "phase": "scan", "step": 0})
                self.assertIn("Local spec v1", str(ws_seen[1][-1]["content"]))
                self.assertIn("Remote Spec", str(ws_seen[2][-1]["content"]))
                self.assertGreater(ws_events[-1]["latency_ms"], 0)
                self.assertEqual(ws_events[-1]["content"], "Local v1 vs Remote v2")

                # 2) Computer + use_browser + workspace_root + hallucinated mcp (mcp=None returns observation)
                pc_replies = iter([
                    '{"tool":"mcp","server":"none","name":"foo"}',
                    '{"tool":"read_file","path":"spec.txt"}',
                    '{"tool":"read_file","path":"spec.txt"}',
                    '{"tool":"web_fetch","url":"https://example.com/spec"}',
                    '{"tool":"done","answer":"PC + WS + Web done"}',
                ])
                pc_seen: list[list[dict[str, Any]]] = []

                async def pc_runner(msgs: list[dict[str, Any]]):
                    pc_seen.append([dict(m) for m in msgs])
                    yield {"type": "done", "content": next(pc_replies)}

                pc_events = [ev async for ev in run_computer_chat_turn(
                    computer_manager=ComputerUseManager(tmp_dir / "pc.json", tmp_dir),
                    conversation_id="c-pc",
                    history=[{"role": "user", "content": "Inspect all"}],
                    media_root=tmp_dir,
                    allow_mutations=False,
                    llm_runner=pc_runner,
                    workspace_manager=WorkspaceManager(tmp_dir / "ws2.json"),
                    workspace_root=ws.resolve(),
                    use_browser=True,
                    compact=True,
                )]
                self.assertIn("Tool error (mcp):", str(pc_seen[1][-1]["content"]))
                self.assertEqual(sum(ev.get("tool") == "read_file" for ev in pc_events), 1)
                self.assertEqual(sum(ev.get("tool") == "web_fetch" for ev in pc_events), 1)
                self.assertGreater(pc_events[-1]["latency_ms"], 0)
                self.assertEqual(pc_events[-1]["content"], "PC + WS + Web done")

                # 3) MCP + use_browser
                mcp_mgr = McpManager(tmp_dir)
                mcp_mgr.call_tool = AsyncMock(return_value={"text": "mcp-ok", "is_error": False, "duration_s": 0.01})
                mcp_ctx = McpTurnContext(
                    manager=mcp_mgr,
                    servers=["docs"],
                    tools=[McpTool("docs", "lookup", "Lookup item", {}, read_only=True, destructive=False)],
                )
                mcp_replies = iter([
                    '{"tool":"web_fetch","url":"https://example.com/spec"}',
                    '{"tool":"mcp","server":"docs","name":"lookup","arguments":{}}',
                    '{"tool":"done","answer":"MCP + Web done"}',
                ])

                async def mcp_runner(msgs: list[dict[str, Any]]):
                    yield {"type": "done", "content": next(mcp_replies)}

                mcp_events = [ev async for ev in run_mcp_chat_turn(
                    ctx=mcp_ctx,
                    conversation_id="c-mcp",
                    history=[{"role": "user", "content": "Check docs and web"}],
                    allow_mutations=False,
                    llm_runner=mcp_runner,
                    use_browser=True,
                )]
                self.assertEqual([ev.get("tool") for ev in mcp_events if ev.get("type") == "tool_log"], ["web_fetch", "mcp"])
                self.assertEqual(mcp_events[-1]["meta"]["mcp_servers"], ["docs"])
                self.assertGreater(mcp_events[-1]["latency_ms"], 0)
                self.assertEqual(mcp_events[-1]["content"], "MCP + Web done")

        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(exercise(Path(tmp)))


@unittest.skipUnless(HAS_FASTAPI and HAS_HTTPX, "FastAPI and httpx are not installed")
class StudioChatCompositionAndResumeTests(unittest.TestCase):
    def _build_client(self, tmp: Path, replies: list[str], calls: list[dict[str, Any]]):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from chat_engine import ChatStore
        from studio_chat_routes import create_chat_router
        from studio_workspace_routes import create_workspace_router

        class _Gateway:
            def status(self) -> dict[str, Any]:
                return {"status": "stopped", "host": "127.0.0.1", "port": 4000}

        async def fake_route(*, requested_model: str, messages: list[dict[str, Any]], **kwargs: Any):
            calls.append({"model": requested_model, "messages": [dict(m) for m in messages], "kwargs": kwargs})
            content = replies.pop(0) if replies else '{"tool":"done","answer":"done"}'
            meta = {
                "model_used": "bridge/ext:99" if requested_model.startswith("bridge/") else requested_model,
                "provider": "web_bridge" if requested_model.startswith("bridge/") else "fake",
                "key_label": "ext:99" if requested_model.startswith("bridge/") else "k",
                "is_fallback": False,
            }
            yield {"type": "meta", **meta}
            yield {"type": "done", "content": content, **meta, "latency_ms": 1.0, "total_tokens": 0}

        store = ChatStore(tmp / "chat.db")
        ws_mgr = WorkspaceManager(tmp / "ws.json")
        pc_mgr = ComputerUseManager(tmp / "pc.json", tmp / "media")
        skill_reg = SkillRegistry(tmp / "skills")
        browser_mgr = MagicMock()
        browser_mgr.status.return_value = {
            "active": False, "engine": "mock-pw", "url": "", "title": "",
            "text_excerpt": "", "links": [], "inputs": [], "screenshot_url": "",
        }
        browser_mgr.navigate = AsyncMock(return_value={
            "active": True,
            "engine": "mock-pw",
            "url": "https://example.com",
            "title": "Example Domain",
            "text_excerpt": "Example domain content",
            "links": [],
            "inputs": [],
            "screenshot_url": "/api/media/files/browser/snap.png",
        })

        mcp_mgr = MagicMock()

        async def fake_tools_for(servers: list[str]):
            if not servers:
                return [], []
            return [McpTool(servers[0], "search", "Search docs", {}, read_only=True, destructive=False)], []

        mcp_mgr.tools_for = AsyncMock(side_effect=fake_tools_for)
        mcp_mgr.tool_is_auto = MagicMock(return_value=True)
        mcp_mgr.get_action = MagicMock(return_value=None)

        app = FastAPI()
        app.include_router(create_workspace_router(ws_mgr))
        app.include_router(create_chat_router(
            store,
            gateway=_Gateway(),
            browser_manager=browser_mgr,
            media_store=None,
            computer_manager=pc_mgr,
            workspace_manager=ws_mgr,
            cfg_path=tmp / "config.yaml",
            env_file=tmp / ".env",
            media_root=tmp / "media",
            _route_chat_turn=fake_route,
            skill_registry=skill_reg,
            mcp_manager=mcp_mgr,
        ))
        return TestClient(app), store, ws_mgr, skill_reg, browser_mgr

    def test_composed_routing_skills_resume_and_standalone_web_bridge(self) -> None:
        import httpx

        orig_client = httpx.AsyncClient
        transport = httpx.MockTransport(
            lambda req: httpx.Response(200, text="Docs v2", headers={"content-type": "text/plain"})
        )

        def patched_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
            kwargs["transport"] = transport
            return orig_client(*args, **kwargs)

        py_cmd = (
            f'& "{sys.executable}" -c "print(99)"'
            if sys.platform == "win32"
            else f'"{sys.executable}" -c "print(99)"'
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ws = root / "project"
            ws.mkdir()
            (ws / "notes.txt").write_text("old-value", encoding="utf-8")

            replies: list[str] = []
            calls: list[dict[str, Any]] = []
            client, store, _ws_mgr, skill_reg, browser_mgr = self._build_client(root, replies, calls)
            skill_reg.save_user_skill(
                "ws-skill", description="Workspace skill", body="Check workspace.", mode="workspace",
            )
            skill_reg.save_user_skill(
                "web-skill", description="Browser skill", body="Check web.", mode="browser",
            )

            with (
                patch("httpx.AsyncClient", side_effect=patched_client),
                patch("browser_paths.socket.getaddrinfo", side_effect=_fake_public_dns),
                patch("computer_agent.get_system_info", return_value={"hostname": "pc", "os": "Windows", "os_release": "11", "cpu_count": 4}),
            ):
                # 1) use_browser + workspace_root -> proposes edit_file -> resume restores use_browser=True
                conv = store.create_conversation(title="composed", model="smart-core")
                replies[:] = [
                    '{"tool":"web_fetch","url":"https://example.com/docs"}',
                    '{"tool":"edit_file","path":"notes.txt","target":"old-value","replacement":"new-value","reason":"update"}',
                    '{"tool":"done","answer":"Updated after web check."}',
                ]
                res1 = client.post(f"/api/chats/{conv['id']}/messages", json={
                    "content": "Update notes from web docs",
                    "workspace_root": str(ws),
                    "use_browser": True,
                    "allow_workspace_mutations": True,
                    "stream": False,
                })
                self.assertEqual(res1.status_code, 200, res1.text)
                assistant1 = res1.json()["assistant_message"]
                self.assertTrue(assistant1["meta"]["agent_routing"]["use_browser"])
                self.assertIn("web_fetch", calls[0]["messages"][0]["content"])
                action_id = assistant1["meta"]["pending_actions"][0]["id"]

                app_res = client.post(f"/api/workspace/actions/{action_id}/approve")
                self.assertEqual(app_res.status_code, 200, app_res.text)

                resumed = client.post(f"/api/chats/{conv['id']}/messages", json={
                    "content": "",
                    "resume_action_id": action_id,
                    "stream": False,
                })
                self.assertEqual(resumed.status_code, 200, resumed.text)
                self.assertEqual(resumed.json()["assistant_message"]["content"], "Updated after web check.")
                # System prompt on resume still exposes browser tools because use_browser=True was restored.
                self.assertIn("web_fetch", calls[-1]["messages"][0]["content"])
                self.assertIn("browser_open", calls[-1]["messages"][0]["content"])

                # 2) use_computer + use_browser + workspace_root: pause on run_terminal -> approve -> resume restores all three
                calls.clear()
                replies[:] = [
                    json.dumps({"tool": "run_terminal", "command": py_cmd, "reason": "Check python"}),
                    '{"tool":"done","answer":"PC+WS+Web resumed cleanly."}',
                ]
                conv2 = store.create_conversation(title="all", model="smart-core")
                res2 = client.post(f"/api/chats/{conv2['id']}/messages", json={
                    "content": "Inspect pc, folder, and web",
                    "use_computer": True,
                    "use_browser": True,
                    "workspace_root": str(ws),
                    "allow_workspace_mutations": True,
                    "stream": False,
                })
                self.assertEqual(res2.status_code, 200, res2.text)
                sys_prompt2 = calls[0]["messages"][0]["content"]
                self.assertIn("capture_screen", sys_prompt2)
                self.assertIn("read_file", sys_prompt2)
                self.assertIn("web_fetch", sys_prompt2)
                pc_assistant = res2.json()["assistant_message"]
                self.assertTrue(pc_assistant["meta"]["agent_routing"]["use_computer"])
                self.assertTrue(pc_assistant["meta"]["agent_routing"]["use_browser"])
                pc_action_id = pc_assistant["meta"]["pending_actions"][0]["id"]

                pc_approved = client.post(f"/api/chats/{conv2['id']}/terminal-actions/{pc_action_id}/approve")
                self.assertEqual(pc_approved.status_code, 200, pc_approved.text)
                self.assertEqual(pc_approved.json()["continuation_error"], "")
                resumed_sys = calls[-1]["messages"][0]["content"]
                self.assertIn("capture_screen", resumed_sys)
                self.assertIn("read_file", resumed_sys)
                self.assertIn("web_fetch", resumed_sys)
                self.assertEqual(client.get(f"/api/chats/{conv2['id']}").json()["messages"][-1]["content"], "PC+WS+Web resumed cleanly.")

                # 3) apply_skill_routing preserves composition for workspace/browser, resets everything on chat
                calls.clear()
                replies[:] = ['{"tool":"done","answer":"ws skill"}']
                res_ws_skill = client.post(f"/api/chats/{conv2['id']}/messages", json={
                    "content": "/ws-skill",
                    "use_computer": True,
                    "use_browser": True,
                    "workspace_root": str(ws),
                    "stream": False,
                })
                self.assertEqual(res_ws_skill.status_code, 200, res_ws_skill.text)
                self.assertIn("capture_screen", calls[0]["messages"][0]["content"])
                self.assertIn("web_fetch", calls[0]["messages"][0]["content"])

                calls.clear()
                replies[:] = ['{"tool":"done","answer":"web skill"}']
                res_web_skill = client.post(f"/api/chats/{conv2['id']}/messages", json={
                    "content": "/web-skill",
                    "workspace_root": str(ws),
                    "stream": False,
                })
                self.assertEqual(res_web_skill.status_code, 200, res_web_skill.text)
                self.assertIn("read_file", calls[0]["messages"][0]["content"])
                self.assertIn("web_fetch", calls[0]["messages"][0]["content"])

                calls.clear()
                replies[:] = ["Translated cleanly."]
                res_chat_skill = client.post(f"/api/chats/{conv2['id']}/messages", json={
                    "content": "/translate bonjour",
                    "use_computer": True,
                    "use_browser": True,
                    "workspace_root": str(ws),
                    "mcp_servers": ["docs"],
                    "stream": False,
                })
                self.assertEqual(res_chat_skill.status_code, 200, res_chat_skill.text)
                self.assertNotIn("capture_screen", calls[0]["messages"][0]["content"])
                self.assertNotIn("web_fetch", calls[0]["messages"][0]["content"])
                self.assertNotIn("MCP tools", calls[0]["messages"][0]["content"])

                # 4) use_browser + mcp_servers composes MCP and web research
                calls.clear()
                replies[:] = ['{"tool":"done","answer":"mcp + web"}']
                res_mcp = client.post(f"/api/chats/{conv2['id']}/messages", json={
                    "content": "Search MCP and web",
                    "use_browser": True,
                    "mcp_servers": ["docs"],
                    "stream": False,
                })
                self.assertEqual(res_mcp.status_code, 200, res_mcp.text)
                sys_mcp = calls[0]["messages"][0]["content"]
                self.assertIn("MCP tools", sys_mcp)
                self.assertIn("web_fetch", sys_mcp)

                # 5) Standalone /web with bridge/* goes through _route_chat_turn and blocks SSRF
                calls.clear()
                replies[:] = ['{"action":"done","answer":"Summarized Example Domain."}']
                conv3 = store.create_conversation(title="web-bridge", model="bridge/ext:99")
                res_web = client.post(f"/api/chats/{conv3['id']}/messages", json={
                    "content": "/web summarize https://example.com",
                    "model": "bridge/ext:99",
                    "stream": False,
                })
                self.assertEqual(res_web.status_code, 200, res_web.text)
                self.assertEqual(calls[0]["model"], "bridge/ext:99")
                browser_mgr.navigate.assert_awaited_once_with("https://example.com", headless=True)
                msg3 = res_web.json()["assistant_message"]
                self.assertEqual(msg3["model_used"], "bridge/ext:99")
                self.assertIn("Summarized Example Domain.", msg3["content"])

                browser_mgr.navigate.reset_mock()
                res_ssrf = client.post(f"/api/chats/{conv3['id']}/messages", json={
                    "content": "/web check http://127.0.0.1:4010/api/session",
                    "model": "bridge/ext:99",
                    "stream": False,
                })
                self.assertEqual(res_ssrf.status_code, 502)
                browser_mgr.navigate.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
