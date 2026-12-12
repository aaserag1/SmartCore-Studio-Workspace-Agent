"""Workspace chat orchestration and public entry points for Studio."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import sys
import time
from typing import Any, AsyncIterator, Callable

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from skills import SkillRegistry, skills_catalog_prompt, use_skill_observation  # noqa: E402
from mcp_agent import McpTurnContext, mcp_observation_message, run_mcp_decision  # noqa: E402
from agent_protocol import (  # noqa: E402
    TOOL_JSON_FORMAT_RULE, ChatInputMessage, WORKSPACE_EDIT_TOOLS, WORKSPACE_READ_TOOLS, describe_tools,
    parse_tool_json,
)

from workspace_actions import (  # noqa: E402
    PROJECT_ROOT, WORKSPACE_COMMAND_TIMEOUT_S, WorkspaceManager, get_workspace_state_path,
)
from workspace_files import (  # noqa: E402
    IGNORED_DIRS, SENSITIVE_BASENAMES, SENSITIVE_DIR_NAMES, SENSITIVE_SUFFIXES,
    is_sensitive_file, list_workspace_tree, preview_file_edit_diff, preview_file_write_diff,
    read_workspace_file, resolve_workspace_path, search_workspace_text, validate_workspace_root,
)

__all__ = [
    "PROJECT_ROOT", "WORKSPACE_COMMAND_TIMEOUT_S", "WorkspaceManager", "get_workspace_state_path",
    "IGNORED_DIRS", "SENSITIVE_BASENAMES", "SENSITIVE_DIR_NAMES", "SENSITIVE_SUFFIXES",
    "is_sensitive_file", "list_workspace_tree", "preview_file_edit_diff", "preview_file_write_diff",
    "read_workspace_file", "resolve_workspace_path", "search_workspace_text", "validate_workspace_root",
    "run_workspace_chat_turn",
]


def _parse_workspace_tool_json(raw_text: str) -> dict[str, Any]:
    return parse_tool_json(
        raw_text, allowed=(*WORKSPACE_READ_TOOLS, *WORKSPACE_EDIT_TOOLS, "run_command", "use_skill", "mcp", "done")
    )


def _extract_mentioned_files(root: Path, prompt_text: str, *, compact: bool = False) -> list[dict[str, Any]]:
    mentions = re.findall(r'(?<![\w@])@("(?:[^"\\\r\n]|\\.)+"|[\w./\\-]+)', prompt_text)
    loaded: list[dict[str, Any]] = []
    seen: set[str] = set()
    for mention in mentions[:2 if compact else 4]:
        try:
            rel = json.loads(mention) if mention.startswith('"') else mention
        except json.JSONDecodeError:
            continue
        if rel in seen:
            continue
        seen.add(rel)
        try:
            excerpt = read_workspace_file(
                root, rel, start_line=1, end_line=160,
                max_chars=800 if compact else 5000, max_scan_bytes=1024 * 1024,
            )
            loaded.append({key: excerpt[key] for key in ("path", "content", "truncated")} if compact else excerpt)
        except Exception:
            continue
    return loaded


async def run_workspace_chat_turn(
    *,
    workspace_manager: WorkspaceManager,
    workspace_root: Path,
    conversation_id: str,
    history: list[dict[str, str]],
    allow_mutations: bool,
    llm_runner: Callable[[list[ChatInputMessage]], AsyncIterator[dict[str, Any]]],
    max_steps: int = 12,
    skill_registry: SkillRegistry | None = None,
    mcp: McpTurnContext | None = None,
    compact: bool = False,
) -> AsyncIterator[dict[str, Any]]:
    """Run a bounded read/search workspace tool loop, pausing for approval on edits/commands."""
    started = time.perf_counter()
    yield {"type": "workspace_status", "phase": "scan", "step": 0}
    user_latest = history[-1]["content"] if history else ""
    mentioned = await asyncio.to_thread(_extract_mentioned_files, workspace_root, user_latest, compact=compact)
    tree_snapshot = await asyncio.to_thread(
        list_workspace_tree, workspace_root,
        max_entries=(16 if mentioned else 32) if compact else 120, max_depth=1 if compact else 3,
    )

    skill_catalog = skill_registry.catalog(workspace_root) if skill_registry else []
    tools_desc = "Available read tools:\n" + describe_tools(
        *WORKSPACE_READ_TOOLS, *(("use_skill",) if skill_catalog else ())
    )
    if allow_mutations:
        tools_desc += (
            "\nMutating tools (each requires a separate approval):\n" + describe_tools(*WORKSPACE_EDIT_TOOLS, "run_command")
        )
    tools_desc += "\nFinal answer:\n" + describe_tools("done")

    system_prompt = (
        "You are SmartCore Local Workspace Agent attached strictly to a user-selected folder.\n"
        f"To call a tool or give the final answer, {TOOL_JSON_FORMAT_RULE}\n"
        "Use the supplied file excerpts or read files with `read_file` or `search_text`. Never invent file contents or command output. "
        "Answer directly when the supplied excerpts contain the answer. The initial listing is a sample. "
        "Try `read_file` with a known path even if it is absent from the listing. "
        "Answer in the user's language. Ask a short clarifying question if the user has not specified what to inspect. "
        "Once you have enough context or after proposing a mutating action, return `done` or the mutating tool JSON.\n\n"
        + tools_desc
        + skills_catalog_prompt(skill_catalog)
        + (mcp.prompt() if mcp else "")
    )

    mentioned_block = (
        "\n\nLoaded file excerpts for this request:\n"
        + json.dumps(mentioned, ensure_ascii=False)
        if mentioned
        else ""
    )

    tree = tree_snapshot["entries"][:80]
    displayed_tree = (
        "\n".join(entry["path"] + ("/" if entry["kind"] == "dir" else "") for entry in tree)
        if compact else json.dumps(tree, ensure_ascii=False)
    )
    context_messages: list[ChatInputMessage] = [
        {"role": "system", "content": system_prompt},
        *[
            {"role": message["role"], "content": message["content"][-900:]} if compact else dict(message)
            for message in history[:-1][-(2 if compact else 6):]
        ],
        {
            "role": "user",
            "content": (
                f"User request:\n{user_latest}\n\n"
                f"Workspace root: {workspace_root}\n"
                + mentioned_block
                + f"\n\nInitial directory sample ({len(tree)} entries):\n"
                + displayed_tree
            ),
        },
    ]

    tool_trace: list[dict[str, Any]] = []
    pending_actions: list[dict[str, Any]] = []
    last_meta: dict[str, Any] = {
        "model_used": "",
        "provider": "workspace_agent",
        "key_label": workspace_root.name,
        "is_fallback": False,
    }
    sent_meta = False
    initial_count = len(context_messages)
    seen_reads: set[tuple] = set()
    if compact:
        max_steps = min(max_steps, 6)

    for note in mcp.notes if mcp else ():
        entry = {"step": 0, "tool": "mcp", "summary": note}
        tool_trace.append(entry)
        yield {"type": "tool_log", **entry}

    for step in range(1, max_steps + 1):
        if step == max_steps and tool_trace:
            context_messages.append(
                {
                    "role": "user",
                    "content": "Final step reached: do NOT call another read tool. Either propose a mutating action (`edit_file`/`write_file`/`run_command`) or return `done` summarizing your findings now.",
                }
            )
        step_reply = ""
        step_error = ""
        yield {"type": "workspace_status", "phase": "model", "step": step}
        prompt_messages = context_messages
        if compact and len(context_messages) > initial_count + 4:
            prompt_messages = context_messages[:initial_count] + context_messages[-4:]
        async for ev in llm_runner(prompt_messages):
            if ev["type"] == "meta":
                last_meta = {
                    "model_used": str(ev.get("model_used") or ""),
                    "provider": str(ev.get("provider") or "workspace_agent"),
                    "key_label": str(ev.get("key_label") or workspace_root.name),
                    "is_fallback": bool(ev.get("is_fallback", False)),
                }
                if not sent_meta:
                    sent_meta = True
                    yield {"type": "meta", **last_meta}
            elif ev["type"] == "done":
                step_reply = str(ev.get("content") or "")
            elif ev["type"] == "error":
                step_error = str(ev.get("message") or "Model error.")

        if step_error:
            yield {"type": "error", "message": step_error}
            return

        decision = _parse_workspace_tool_json(step_reply)
        tool = str(decision.get("tool", "done")).strip().lower()
        if tool in WORKSPACE_READ_TOOLS:
            fields = {"list_files": ("path",), "search_text": ("query",), "read_file": ("path", "start_line", "end_line")}
            signature = (tool, *(str(decision.get(field) or "").strip() for field in fields[tool]))
            if signature in seen_reads:
                context_messages.append({"role": "assistant", "content": step_reply})
                context_messages.append({
                    "role": "user",
                    "content": "You already requested this exact read. Use the results, choose a narrower or different read, or answer now.",
                })
                continue
            seen_reads.add(signature)
            yield {"type": "workspace_status", "phase": "read", "step": step}

        if tool == "list_files":
            rel = str(decision.get("path") or ".")
            try:
                res = await asyncio.to_thread(
                    list_workspace_tree, workspace_root, subpath=rel,
                    max_entries=48 if compact else 160, max_depth=2 if compact else 4,
                )
                summary = f"Listed `{rel}` ({len(res['entries'])} entries)"
                obs_json = json.dumps({
                    "entries": [item["path"] for item in res["entries"]] if compact else res["entries"][:100],
                    "truncated": res["truncated"] or len(res["entries"]) > 100,
                }, ensure_ascii=False)
            except Exception as exc:
                summary = f"list_files `{rel}` error: {exc}"
                obs_json = json.dumps({"error": str(exc)})
            entry = {"step": step, "tool": "list_files", "summary": summary}
            tool_trace.append(entry)
            yield {"type": "tool_log", **entry}
            context_messages.append({"role": "assistant", "content": step_reply})
            context_messages.append({"role": "user", "content": f"Tool result (list_files):\n{obs_json}"})
            continue

        if tool == "search_text":
            q = str(decision.get("query") or "").strip()
            try:
                res = await asyncio.to_thread(
                    search_workspace_text, workspace_root, q,
                    max_matches=8 if compact else 30, max_examined=700 if compact else 2000,
                )
                summary = f"Searched `{q}` ({len(res['matches'])} matches)"
                obs_json = json.dumps(res, ensure_ascii=False)
            except Exception as exc:
                summary = f"search_text `{q}` error: {exc}"
                obs_json = json.dumps({"error": str(exc)})
            entry = {"step": step, "tool": "search_text", "summary": summary}
            tool_trace.append(entry)
            yield {"type": "tool_log", **entry}
            context_messages.append({"role": "assistant", "content": step_reply})
            context_messages.append({"role": "user", "content": f"Tool result (search_text):\n{obs_json}"})
            continue

        if tool == "use_skill" and skill_catalog:
            summary, observation = use_skill_observation(skill_registry, str(decision.get("name") or ""), workspace_root)
            entry = {"step": step, "tool": "use_skill", "summary": summary}
            tool_trace.append(entry)
            yield {"type": "tool_log", **entry}
            context_messages.append({"role": "assistant", "content": step_reply})
            context_messages.append({"role": "user", "content": f"Tool result (use_skill):\n{observation}"})
            continue

        if tool == "mcp":
            if mcp is None or not mcp.active:
                context_messages.append({"role": "assistant", "content": step_reply})
                context_messages.append({"role": "user", "content": "Tool error (mcp): no MCP servers are connected to this chat."})
                continue
            outcome = await run_mcp_decision(
                mcp, decision, conversation_id=conversation_id,
                allow_mutations=allow_mutations, workspace_root=str(workspace_root),
            )
            entry = {"step": step, "tool": "mcp", "summary": outcome.summary}
            tool_trace.append(entry)
            yield {"type": "tool_log", **entry}
            if outcome.kind == "pending" and outcome.action is not None:
                action = outcome.action
                pending_actions.append(action)
                yield {"type": "pending_action", "action": action}
                answer = (f"{action['reason']}\n\n" if action["reason"] else "") + (
                    f"Proposed MCP tool `{action['args']['server']} › {action['args']['name']}`. "
                    "Review the arguments below and click **Approve** to run it."
                )
                yield {"type": "delta", "content": answer}
                yield {
                    "type": "done",
                    "content": answer,
                    **last_meta,
                    "latency_ms": 0.0,
                    "total_tokens": 0,
                    "meta": {
                        "workspace_root": str(workspace_root),
                        "tool_trace": tool_trace,
                        "pending_actions": pending_actions,
                    },
                }
                return
            context_messages.append({"role": "assistant", "content": step_reply})
            context_messages.append(mcp_observation_message(outcome, decision))
            continue

        if tool == "read_file":
            rel = str(decision.get("path") or "")
            try:
                # Inside the try: model-supplied values like "ten" must not abort the stream.
                s_line = int(decision.get("start_line") or 1)
                e_line = int(decision.get("end_line") or 360)
                res = await asyncio.to_thread(
                    read_workspace_file, workspace_root, rel, start_line=s_line, end_line=e_line,
                    max_chars=2400 if compact else 16000, max_scan_bytes=1024 * 1024,
                )
                summary = f"Read `{res['path']}` (L{res['start_line']}-L{res['end_line']})"
                obs_json = json.dumps(res, ensure_ascii=False)
            except Exception as exc:
                summary = f"read_file `{rel}` error: {exc}"
                obs_json = json.dumps({"error": str(exc)})
            entry = {"step": step, "tool": "read_file", "summary": summary}
            tool_trace.append(entry)
            yield {"type": "tool_log", **entry}
            context_messages.append({"role": "assistant", "content": step_reply})
            context_messages.append({"role": "user", "content": f"Tool result (read_file):\n{obs_json}"})
            continue

        if tool in ("write_file", "edit_file", "run_command"):
            if not allow_mutations:
                msg = (
                    f"Model requested mutating tool `{tool}`, which is blocked because this chat is in Read-Only mode."
                )
                yield {"type": "delta", "content": msg}
                yield {
                    "type": "done",
                    "content": msg,
                    **last_meta,
                    "latency_ms": 0.0,
                    "total_tokens": 0,
                    "meta": {"workspace_root": str(workspace_root), "tool_trace": tool_trace, "pending_actions": []},
                }
                return

            try:
                action = workspace_manager.propose_action(
                    conversation_id=conversation_id,
                    workspace_root=workspace_root,
                    tool_name=tool,
                    args={k: v for k, v in decision.items() if k not in ("tool", "reason")},
                    reason=str(decision.get("reason") or ""),
                )
                pending_actions.append(action)
                entry = {
                    "step": step,
                    "tool": tool,
                    "summary": f"Proposed `{tool}` (awaiting user approval)",
                }
                tool_trace.append(entry)
                yield {"type": "tool_log", **entry}
                yield {"type": "pending_action", "action": action}
                answer = (
                    f"{action['reason']}\n\n" if action["reason"] else ""
                ) + f"Proposed `{tool}` inside `{workspace_root.name}`. Review the preview below and click **Approve** to execute."
                yield {"type": "delta", "content": answer}
                yield {
                    "type": "done",
                    "content": answer,
                    **last_meta,
                    "latency_ms": 0.0,
                    "total_tokens": 0,
                    "meta": {
                        "workspace_root": str(workspace_root),
                        "tool_trace": tool_trace,
                        "pending_actions": pending_actions,
                    },
                }
                return
            except Exception as exc:
                context_messages.append({"role": "assistant", "content": step_reply})
                context_messages.append(
                    {"role": "user", "content": f"Tool error ({tool}): {exc}. Adjust or answer."}
                )
                continue

        final_answer = str(decision.get("answer") or step_reply).strip()
        yield {"type": "delta", "content": final_answer}
        yield {
            "type": "done",
            "content": final_answer,
            **last_meta,
            "latency_ms": (time.perf_counter() - started) * 1000,
            "total_tokens": 0,
            "meta": {
                "workspace_root": str(workspace_root),
                "tool_trace": tool_trace,
                "pending_actions": pending_actions,
            },
        }
        return

    fallback_summary = (
        f"فحصت {len(tool_trace)} خطوة في `{workspace_root.name}` ووصلت لحد القراءة. حدّد الملف أو المجلد اللي تحب أكمل فيه."
        if re.search("[\u0600-\u06ff]", user_latest)
        else f"Reached the read limit after {len(tool_trace)} steps in `{workspace_root.name}`. Ask about a specific file or directory."
    )
    yield {"type": "delta", "content": fallback_summary}
    yield {
        "type": "done",
        "content": fallback_summary,
        **last_meta,
        "latency_ms": (time.perf_counter() - started) * 1000,
        "total_tokens": 0,
        "meta": {
            "workspace_root": str(workspace_root),
            "tool_trace": tool_trace,
            "pending_actions": pending_actions,
        },
    }
