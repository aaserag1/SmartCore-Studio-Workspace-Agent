"""Convert chat turns to a web prompt and optional local screenshot."""

from __future__ import annotations

import json
import re

from agent_protocol import ChatInputMessage, message_text


def format_messages_for_web_chat(
    messages: list[ChatInputMessage],
    *,
    send_history: bool = True,
) -> str:
    """Format OpenAI-style chat messages for a single web chat prompt input."""
    system_notes: list[str] = []
    convo: list[tuple[str, str]] = []
    current_request: str | None = None
    snapshot = ""
    snapshot_index = -1
    for message in messages:
        role = str(message.get("role", "user")).strip().lower()
        content = message_text(message.get("content")).strip()
        if not content:
            continue
        if role == "system":
            system_notes.append(content)
        elif role in ("user", "assistant"):
            if role == "user" and content.startswith("User request:\n"):
                request, separator, captured = content.partition("\n\nLocal Machine Snapshot:\n")
                if separator:
                    current_request = request
                    snapshot = captured
                    snapshot_index = len(convo)
                    content = request
            convo.append((role, content))
    if not convo:
        return "\n\n".join(system_notes)

    lines: list[str] = []
    if system_notes:
        lines.append("[System Instructions]\n" + "\n".join(system_notes))
    history_parts: list[str] = []
    budget = 9_000
    if send_history:
        for index in range(len(convo) - 2, max(-1, len(convo) - 8), -1):
            if index == snapshot_index:
                continue
            role, content = convo[index]
            directive = re.sub(r"^(?:```(?:json)?|json)\s*", "", content, flags=re.IGNORECASE)
            if role == "assistant" and re.match(r'^\{\s*"(?:tool|action)"\s*:', directive):
                try:
                    json.JSONDecoder().raw_decode(directive)
                except json.JSONDecodeError:
                    continue
            entry = f"{'User' if role == 'user' else 'Assistant'}: {content}"
            # Keep complete messages. Partial JSON in history can look like a tool call.
            if len(entry) <= budget:
                history_parts.append(entry)
                budget -= len(entry)
    if history_parts:
        lines.append("[Conversation Context]\n" + "\n\n".join(reversed(history_parts)))

    latest = convo[-1][1]
    if current_request is not None:
        observation = f"\n\nLatest instruction or tool result:\n{latest}" if snapshot_index < len(convo) - 1 else ""
        latest = f"{current_request}\n\nLocal Machine Snapshot:\n{snapshot}{observation}"
    if history_parts or snapshot:
        latest = "[Current Request]\n" + latest
    lines.append(latest)
    return "\n\n".join(lines)


def latest_bridge_attachment(messages: list[ChatInputMessage]) -> dict[str, str] | None:
    for message in reversed(messages):
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for part in reversed(content):
            if not isinstance(part, dict) or part.get("type") != "image_url":
                continue
            image = part.get("image_url")
            url = str(image.get("url", "")) if isinstance(image, dict) else ""
            prefix = "data:image/png;base64,"
            if not url.startswith(prefix) or len(url) > len(prefix) + 11_184_812:
                raise ValueError("The Web Chat Bridge supports one local PNG attachment up to 8 MiB.")
            return {"name": "smartcore-screen.png", "mime_type": "image/png", "base64": url[len(prefix):]}
    return None
