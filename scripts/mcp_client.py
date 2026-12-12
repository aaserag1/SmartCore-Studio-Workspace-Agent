"""MCP (Model Context Protocol) client: server config, live connections, tool calls.

SmartCore acts as an MCP *client*. Users register servers (local stdio processes
or remote Streamable HTTP / SSE endpoints) in ``.smartcore/mcp_servers.json``
using the common ``mcpServers`` layout, so configs from other MCP hosts can be
pasted in as-is. Studio agents then see the tools of the servers selected for a
chat and call them through the JSON-text agent protocol (see ``mcp_agent.py``).

Security model:
- Only the user registers servers (Studio UI/API). Launch definitions
  (command/args/cwd/env/url) are fingerprinted when saved from the UI; a
  hand-edited or imported definition stays "untrusted" until confirmed.
- ``${VAR}`` references in ``env``/``headers`` resolve from the key vault
  (.env) at connect time, so secrets do not have to live in the config file.
- Tools without ``readOnlyHint`` require per-call approval unless the user put
  them on the server's ``alwaysAllow`` list.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from mcp_config import (
    ENV_REF_RE, MAX_CALL_TIMEOUT_S, SERVER_NAME_RE, TRANSPORTS,
    McpConfigStore, McpError, launch_fingerprint, normalize_server_config, parse_import_payload, resolve_env_refs,
)
from mcp_connection import CLIENT_NAME, McpConnection, _now, describe_exception, mcp_available
from mcp_tools import MAX_RESULT_CHARS, McpTool, _clip, format_call_result, tool_from_listing

__all__ = [
    "McpConfigStore", "McpError", "McpManager", "McpTool", "describe_exception", "format_call_result",
    "launch_fingerprint", "mcp_available", "normalize_server_config", "parse_import_payload",
    "resolve_env_refs", "tool_from_listing", "CLIENT_NAME", "CONNECT_TIMEOUT_S", "DEFAULT_CALL_TIMEOUT_S",
    "ENV_REF_RE", "ERROR_RETRY_AFTER_S", "MAX_CALL_TIMEOUT_S", "MAX_RESULT_CHARS", "SERVER_NAME_RE", "TRANSPORTS",
]

CONNECT_TIMEOUT_S = 45.0
DEFAULT_CALL_TIMEOUT_S = 120.0
ERROR_RETRY_AFTER_S = 20.0


class McpManager:
    """Owns MCP connections plus approval-gated MCP tool actions."""

    def __init__(self, data_root: Path, *, env_provider: Callable[[], dict[str, str]] | None = None) -> None:
        self.store = McpConfigStore(data_root)
        self.log_dir = data_root / ".smartcore" / "logs"
        self.env_provider = env_provider or (lambda: dict(os.environ))
        self._conns: dict[str, McpConnection] = {}
        self._actions: dict[str, dict[str, Any]] = {}
        self._action_tasks: dict[str, asyncio.Task[Any]] = {}

    # -- connections -----------------------------------------------------------
    def _current(self, name: str) -> McpConnection | None:
        conn = self._conns.get(name)
        if conn is None:
            return None
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if conn.loop is not loop and (loop is not None or conn.loop.is_closed()):
            # Created on another (possibly closed) event loop; unusable here.
            self._conns.pop(name, None)
            return None
        return conn

    async def connect(self, name: str, *, force: bool = False) -> McpConnection:
        if not mcp_available():
            raise McpError("The `mcp` Python package is not installed (pip install -r requirements.txt).")
        try:
            cfg = self.store.get(name)
        except KeyError as exc:
            raise McpError(f"MCP server {name!r} is not configured.") from exc
        if cfg.get("disabled"):
            raise McpError(f"MCP server {name!r} is disabled.")
        if not self.store.is_trusted(name, cfg):
            raise McpError(f"MCP server {name!r} changed outside Studio; confirm it in Integrations first.")

        conn = self._current(name)
        if conn is not None:
            stale = conn.fingerprint != launch_fingerprint(cfg) or conn.status == "disconnected"
            recent_error = conn.status == "error" and time.monotonic() - conn.failed_at < ERROR_RETRY_AFTER_S
            if conn.status == "error" and recent_error and not force and not stale:
                raise McpError(conn.error)
            if force or stale or conn.status == "error":
                await conn.close()
                conn = None
        if conn is None:
            conn = McpConnection(name, cfg, self.env_provider(), self.log_dir / f"mcp-{name}.log")
            self._conns[name] = conn
        conn.cfg = cfg  # pick up timeout / alwaysAllow edits without reconnecting
        await conn.wait_ready(CONNECT_TIMEOUT_S)
        if conn.status != "connected":
            raise McpError(conn.error or f"MCP server {name!r} is not connected.")
        return conn

    async def disconnect(self, name: str) -> None:
        conn = self._current(name)
        if conn is not None:
            self._conns.pop(name, None)
            await conn.close()

    async def shutdown(self) -> None:
        for name in list(self._conns):
            try:
                await self.disconnect(name)
            except Exception:  # noqa: BLE001
                pass

    def server_status(self, name: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = cfg if cfg is not None else self.store.servers().get(name, {})
        conn = self._current(name)
        allow = set(cfg.get("alwaysAllow") or [])
        if cfg.get("type") == "invalid":
            status, error = "invalid", str(cfg.get("error") or "")
        elif cfg.get("disabled"):
            status, error = "disabled", ""
        elif not self.store.is_trusted(name, cfg):
            status, error = "untrusted", ""
        elif conn is None:
            status, error = "idle", ""
        else:
            status, error = conn.status, conn.error
        tools = conn.tools if conn is not None and status in ("connected", "disconnected") else []
        return {
            "name": name,
            "type": cfg.get("type", "invalid"),
            "command": cfg.get("command", ""),
            "args": cfg.get("args", []),
            "cwd": cfg.get("cwd", ""),
            "env": cfg.get("env", {}),
            "url": cfg.get("url", ""),
            "headers": cfg.get("headers", {}),
            "timeout": cfg.get("timeout"),
            "description": cfg.get("description", ""),
            "disabled": bool(cfg.get("disabled")),
            "trusted": status != "untrusted" and status != "invalid",
            "always_allow": sorted(allow),
            "status": status,
            "error": error,
            "server_info": conn.server_info if conn is not None else {},
            "tools": [tool.as_dict(always_allow=tool.name in allow) for tool in tools],
        }

    def list_servers(self) -> list[dict[str, Any]]:
        return [self.server_status(name, cfg) for name, cfg in sorted(self.store.servers().items())]

    def tool_is_auto(self, tool: McpTool) -> bool:
        try:
            allow = self.store.get(tool.server).get("alwaysAllow") or []
        except (KeyError, McpError):
            return False
        return tool.read_only or tool.name in allow

    async def tools_for(self, servers: list[str]) -> tuple[list[McpTool], list[str]]:
        """Connect to the selected servers; return their tools plus per-server problems."""
        names = [name for name in dict.fromkeys(servers) if name]
        results = await asyncio.gather(*(self.connect(name) for name in names), return_exceptions=True)
        tools: list[McpTool] = []
        notes: list[str] = []
        for name, result in zip(names, results):
            if isinstance(result, BaseException):
                message = str(result) if isinstance(result, McpError) else describe_exception(result)
                notes.append(f"MCP `{name}` unavailable: {(message.splitlines() or ['unknown error'])[0]}")
            else:
                tools.extend(result.tools)
        return tools, notes

    async def call_tool(self, server: str, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        conn = await self.connect(server)
        session = conn.session
        if session is None:
            raise McpError(f"MCP server {server!r} is not connected.")
        timeout = float(conn.cfg.get("timeout") or DEFAULT_CALL_TIMEOUT_S)
        started = time.monotonic()
        try:
            result = await session.call_tool(tool, arguments, read_timeout_seconds=timeout)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            message = describe_exception(exc)
            if any(word in message.lower() for word in ("closed", "broken", "endofstream", "connection")):
                conn.mark_broken(message)
            raise McpError(f"{server}/{tool} failed: {message}") from exc
        text, is_error = format_call_result(result.model_dump(by_alias=True, exclude_none=True))
        return {
            "server": server,
            "tool": tool,
            "text": text,
            "is_error": is_error,
            "duration_s": round(time.monotonic() - started, 2),
        }

    # -- approval-gated actions ------------------------------------------------
    def list_actions(self, *, conversation_id: str | None = None) -> list[dict[str, Any]]:
        items = [dict(a) for a in self._actions.values()]
        if conversation_id:
            items = [a for a in items if a.get("conversation_id") == conversation_id]
        return list(reversed(items))

    def get_action(self, action_id: str) -> dict[str, Any] | None:
        action = self._actions.get(action_id)
        return dict(action) if action is not None else None

    def propose_action(
        self,
        *,
        conversation_id: str,
        server: str,
        tool: str,
        arguments: dict[str, Any],
        reason: str = "",
        workspace_root: str = "",
        destructive: bool = True,
    ) -> dict[str, Any]:
        action_id = "mcp_" + uuid.uuid4().hex[:12]
        now = _now()
        preview = f"MCP {server} › {tool}\n" + _clip(json.dumps(arguments, ensure_ascii=False, indent=2), 6000)
        action = {
            "id": action_id,
            "scope": "mcp",
            "conversation_id": conversation_id,
            "workspace_root": workspace_root,
            "tool": "mcp_call",
            "args": {"server": server, "name": tool, "arguments": arguments},
            "reason": reason,
            "preview": preview,
            "risk_level": "high" if destructive else "normal",
            "status": "pending",
            "output": "",
            "error": "",
            "created_at": now,
            "updated_at": now,
        }
        self._actions[action_id] = action
        return dict(action)

    async def approve_action(self, action_id: str) -> dict[str, Any]:
        action = self._actions.get(action_id)
        if action is None:
            raise ValueError(f"MCP action {action_id!r} not found.")
        if action["status"] != "pending":
            raise ValueError(f"MCP action is already {action['status']}.")
        action["status"] = "running"
        args = action["args"]
        call = asyncio.create_task(self.call_tool(args["server"], args["name"], dict(args.get("arguments") or {})))
        self._action_tasks[action_id] = call
        try:
            result = await call
            action["status"] = "failed" if result["is_error"] else "executed"
            action["output"] = result["text"]
            if result["is_error"]:
                action["error"] = "The MCP tool reported an error."
        except asyncio.CancelledError:
            if not call.cancelled():
                raise
            action["status"] = "cancelled"
            action["error"] = "MCP tool call was cancelled by the user."
        except Exception as exc:  # noqa: BLE001
            action["status"] = "failed"
            action["error"] = describe_exception(exc) if not isinstance(exc, McpError) else str(exc)
        finally:
            self._action_tasks.pop(action_id, None)
        action["updated_at"] = _now()
        return dict(action)

    def cancel_action(self, action_id: str) -> dict[str, Any]:
        action = self._actions.get(action_id)
        if action is None:
            raise ValueError(f"MCP action {action_id!r} not found.")
        task = self._action_tasks.get(action_id)
        if action["status"] != "running" or task is None or task.done():
            raise ValueError(f"MCP action is not running (status: {action['status']}).")
        task.cancel()
        return {**action, "cancel_requested": True}

    def reject_action(self, action_id: str) -> dict[str, Any]:
        action = self._actions.get(action_id)
        if action is None:
            raise ValueError(f"MCP action {action_id!r} not found.")
        if action["status"] != "pending":
            raise ValueError(f"MCP action is already {action['status']}.")
        action["status"] = "rejected"
        action["updated_at"] = _now()
        return dict(action)
