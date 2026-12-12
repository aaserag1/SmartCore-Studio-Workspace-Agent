"""Manage a single MCP SDK session and its transport on one owning task."""

from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack
from datetime import datetime, timezone
from pathlib import Path
import time
from typing import Any

from mcp_config import McpError, launch_fingerprint, resolve_env_refs
from mcp_tools import McpTool, tool_from_listing


CLIENT_NAME = "smartcore-studio"


def mcp_available() -> bool:
    try:
        import mcp  # noqa: F401
    except ImportError:
        return False
    return True


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def describe_exception(exc: BaseException) -> str:
    """Flatten anyio exception groups into the first meaningful message."""
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


class McpConnection:
    """One live MCP session, owned by a dedicated task so the SDK's anyio
    contexts are entered and exited in the same task."""

    def __init__(self, name: str, cfg: dict[str, Any], env_map: dict[str, str], log_path: Path) -> None:
        self.name = name
        self.cfg = cfg
        self.fingerprint = launch_fingerprint(cfg)
        self.status = "connecting"
        self.error = ""
        self.failed_at = 0.0
        self.tools: list[McpTool] = []
        self.server_info: dict[str, Any] = {}
        self.session: Any = None
        self.loop = asyncio.get_running_loop()
        self._env_map = env_map
        self._log_path = log_path
        self._ready = asyncio.Event()
        self._stop = asyncio.Event()
        self._task = asyncio.create_task(self._run(), name=f"mcp:{name}")

    async def _open_transport(self, stack: AsyncExitStack) -> tuple[Any, Any]:
        kind = self.cfg["type"]
        if kind == "stdio":
            from mcp.client.stdio import StdioServerParameters, stdio_client

            env = resolve_env_refs(self.cfg.get("env") or {}, self._env_map)
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            errlog = stack.enter_context(open(self._log_path, "a", encoding="utf-8", errors="replace"))
            errlog.write(f"\n--- {_now()} starting {self.cfg['command']} ---\n")
            errlog.flush()
            params = StdioServerParameters(
                command=self.cfg["command"],
                args=list(self.cfg.get("args") or []),
                env=env or None,
                cwd=self.cfg.get("cwd") or None,
            )
            return await stack.enter_async_context(stdio_client(params, errlog=errlog))

        headers = resolve_env_refs(self.cfg.get("headers") or {}, self._env_map)
        if kind == "sse":
            from mcp.client.sse import sse_client

            return await stack.enter_async_context(sse_client(self.cfg["url"], headers=headers or None, timeout=30.0))

        import httpx2
        from mcp.client.streamable_http import streamable_http_client
        from mcp.shared._httpx_utils import create_mcp_http_client

        http_client = create_mcp_http_client(headers=headers or None, timeout=httpx2.Timeout(30.0, read=300.0))
        await stack.enter_async_context(http_client)
        return await stack.enter_async_context(streamable_http_client(self.cfg["url"], http_client=http_client))

    async def _run(self) -> None:
        from mcp.client.session import ClientSession
        from mcp.types import Implementation

        try:
            async with AsyncExitStack() as stack:
                read, write = await self._open_transport(stack)
                session = await stack.enter_async_context(
                    ClientSession(read, write, client_info=Implementation(name=CLIENT_NAME, version="2.0.0"))
                )
                init = await session.initialize()
                info = init.model_dump(by_alias=True, exclude_none=True)
                self.server_info = {
                    "name": (info.get("serverInfo") or {}).get("name", ""),
                    "version": (info.get("serverInfo") or {}).get("version", ""),
                    "protocol_version": info.get("protocolVersion", ""),
                    "instructions": str(info.get("instructions") or "")[:1000],
                }
                self.tools = await self._list_all_tools(session)
                self.session = session
                self.status = "connected"
                self._ready.set()
                await self._stop.wait()
        except asyncio.CancelledError:
            if not self._ready.is_set() and self.status != "error":
                self._fail("Connection cancelled.")
        except BaseException as exc:  # noqa: BLE001 - surfaced to the UI, never raised
            self._fail(str(exc) if isinstance(exc, McpError) else describe_exception(exc))
        finally:
            self.session = None
            if self.status == "connected":
                self.status = "disconnected"
            self._ready.set()

    def _fail(self, message: str) -> None:
        tail = self.stderr_tail()
        self.status = "error"
        self.error = message + (f"\n{tail}" if tail else "")
        self.failed_at = time.monotonic()

    async def _list_all_tools(self, session: Any) -> list[McpTool]:
        tools: list[McpTool] = []
        cursor: str | None = None
        for _ in range(20):  # pagination guard
            if cursor:
                from mcp.types import PaginatedRequestParams

                listed = await session.list_tools(params=PaginatedRequestParams(cursor=cursor))
            else:
                listed = await session.list_tools()
            data = listed.model_dump(by_alias=True, exclude_none=True)
            tools.extend(tool_from_listing(self.name, item) for item in data.get("tools") or [])
            cursor = data.get("nextCursor")
            if not cursor:
                break
        return [tool for tool in tools if tool.name]

    def stderr_tail(self, lines: int = 8) -> str:
        if self.cfg.get("type") != "stdio":
            return ""
        try:
            text = self._log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        tail = text.rsplit("--- ", 1)[-1].splitlines()[1:]
        return "\n".join(tail[-lines:]).strip()

    async def wait_ready(self, timeout_s: float) -> None:
        try:
            await asyncio.wait_for(self._ready.wait(), timeout_s)
        except asyncio.TimeoutError:
            self._fail(f"Timed out after {int(timeout_s)}s while starting the server.")
            await self.close()

    def mark_broken(self, message: str) -> None:
        self._fail(message)
        self._stop.set()

    async def close(self) -> None:
        self._stop.set()
        if self._task.done():
            return
        try:
            await asyncio.wait_for(asyncio.shield(self._task), 5.0)
        except (asyncio.TimeoutError, Exception):
            self._task.cancel()
            try:
                await self._task
            except BaseException:  # noqa: BLE001
                pass
