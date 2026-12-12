"""MCP tool descriptors and bounded rendering of call results."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any


MAX_RESULT_CHARS = 12000


@dataclass(frozen=True)
class McpTool:
    server: str
    name: str
    description: str
    input_schema: dict[str, Any]
    read_only: bool
    destructive: bool
    title: str = ""

    def as_dict(self, *, always_allow: bool = False) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "input_schema": self.input_schema,
            "read_only": self.read_only,
            "destructive": self.destructive,
            "always_allow": always_allow,
        }


def tool_from_listing(server: str, data: dict[str, Any]) -> McpTool:
    annotations = data.get("annotations") or {}
    return McpTool(
        server=server,
        name=str(data.get("name") or ""),
        title=str(data.get("title") or annotations.get("title") or ""),
        description=str(data.get("description") or "").strip(),
        input_schema=data.get("inputSchema") if isinstance(data.get("inputSchema"), dict) else {},
        read_only=annotations.get("readOnlyHint") is True,
        destructive=annotations.get("destructiveHint") is not False and annotations.get("readOnlyHint") is not True,
    )


def _clip(text: str, limit: int = MAX_RESULT_CHARS) -> str:
    if len(text) <= limit:
        return text
    head = int(limit * 0.7)
    return f"{text[:head]}\n... [{len(text) - limit} characters truncated] ...\n{text[-(limit - head):]}"


def format_call_result(data: dict[str, Any]) -> tuple[str, bool]:
    """Turn a CallToolResult dump into plain text for models and the UI."""
    parts: list[str] = []
    for item in data.get("content") or []:
        kind = item.get("type")
        if kind == "text":
            parts.append(str(item.get("text") or ""))
        elif kind == "image":
            parts.append(f"[image {item.get('mimeType', '')}, {len(str(item.get('data') or '')) * 3 // 4} bytes]")
        elif kind == "audio":
            parts.append(f"[audio {item.get('mimeType', '')}]")
        elif kind == "resource":
            res = item.get("resource") or {}
            parts.append(str(res.get("text")) if res.get("text") else f"[resource {res.get('uri', '')}]")
        elif kind == "resource_link":
            parts.append(f"[resource link {item.get('name', '')}: {item.get('uri', '')}]")
    text = "\n".join(p for p in parts if p).strip()
    structured = data.get("structuredContent")
    if not text and structured is not None:
        text = json.dumps(structured, ensure_ascii=False, indent=2)
    return _clip(text or "(empty result)"), bool(data.get("isError"))
