"""Workspace chat orchestration and public entry points for Studio."""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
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


def _extract_mentioned_files(root: Path, prompt_text: str) -> list[dict[str, Any]]:
    mentions = re.findall(r"@([A-Za-z0-9_.\-/\\]+)", prompt_text)
    loaded: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rel in mentions[:4]:
        if rel in seen:
            continue
        seen.add(rel)
        try:
            loaded.append(read_workspace_file(root, rel, start_line=1, end_line=160, max_chars=5000))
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
) -> AsyncIterator[dict[str, Any]]:
    """Run a bounded read/search workspace tool loop, pausing for approval on edits/commands."""
    tree_snapshot = list_workspace_tree(workspace_root, max_entries=120, max_depth=3)
    user_latest = history[-1]["content"] if history else ""
    mentioned = _extract_mentioned_files(workspace_root, user_latest)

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
        "Never invent file contents or command output — read files first with `read_file` or `search_text`. "
        "Once you have enough context or after proposing a mutating action, return `done` or the mutating tool JSON.\n\n"
        + tools_desc
        + skills_catalog_prompt(skill_catalog)
        + (mcp.prompt() if mcp else "")
    )

    mentioned_block = (
        "\n\nExplicitly @mentioned file excerpts:\n"
        + json.dumps(mentioned, ensure_ascii=False)
        if mentioned
        else ""
    )

    context_messages: list[ChatInputMessage] = [
        {"role": "system", "content": system_prompt},
        *[dict(message) for message in history[:-1][-6:]],
        {
            "role": "user",
            "content": (
                f"User request:\n{user_latest}\n\n"
                f"Workspace root: {workspace_root}\n"
                f"Initial directory tree ({len(tree_snapshot['entries'])} entries):\n"
                + json.dumps(tree_snapshot["entries"][:80], ensure_ascii=False)
                + mentioned_block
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
        async for ev in llm_runner(context_messages):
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

        if tool == "list_files":
            rel = str(decision.get("path") or ".")
            try:
                res = list_workspace_tree(workspace_root, subpath=rel, max_entries=160, max_depth=4)
                summary = f"Listed `{rel}` ({len(res['entries'])} entries)"
                obs_json = json.dumps(res["entries"][:100], ensure_ascii=False)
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
                res = search_workspace_text(workspace_root, q, max_matches=30)
                summary = f"Searched `{q}` ({len(res['matches'])} matches)"
                obs_json = json.dumps(res["matches"], ensure_ascii=False)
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
                res = read_workspace_file(
                    workspace_root, rel, start_line=s_line, end_line=e_line, max_chars=16000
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
            "latency_ms": 0.0,
            "total_tokens": 0,
            "meta": {
                "workspace_root": str(workspace_root),
                "tool_trace": tool_trace,
                "pending_actions": pending_actions,
            },
        }
        return

    fallback_summary = (
        f"Completed {len(tool_trace)} workspace read steps in `{workspace_root.name}`."
    )
    yield {"type": "delta", "content": fallback_summary}
    yield {
        "type": "done",
        "content": fallback_summary,
        **last_meta,
        "latency_ms": 0.0,
        "total_tokens": 0,
        "meta": {
            "workspace_root": str(workspace_root),
            "tool_trace": tool_trace,
            "pending_actions": pending_actions,
        },
    }
