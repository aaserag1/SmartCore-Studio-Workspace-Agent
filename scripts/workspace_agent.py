"""Workspace chat orchestration and public entry points for Studio."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import sys
from typing import Any, AsyncIterator, Callable

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agent_loop import (  # noqa: E402
    AgentTurnState,
    describe_browser_tools_prompt,
    emit_mcp_notes,
    final_step_nudge,
    invoke_llm_step,
    propose_action_turn,
    run_browser_research_step,
    run_mcp_step,
    run_skill_step,
    run_workspace_read_step,
)
from skills import SkillRegistry, skills_catalog_prompt  # noqa: E402
from mcp_agent import McpTurnContext  # noqa: E402
from agent_protocol import (  # noqa: E402
    TOOL_JSON_FORMAT_RULE, ChatInputMessage, WORKSPACE_EDIT_TOOLS, WORKSPACE_READ_TOOLS,
    describe_tools, parse_tool_json,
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


def _parse_workspace_tool_json(raw_text: str, *, extra_allowed: tuple[str, ...] = ()) -> dict[str, Any]:
    return parse_tool_json(
        raw_text,
        allowed=(*WORKSPACE_READ_TOOLS, *WORKSPACE_EDIT_TOOLS, "run_command", "use_skill", "mcp", *extra_allowed, "done"),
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
    browser_manager: Any = None,
    use_browser: bool = False,
) -> AsyncIterator[dict[str, Any]]:
    """Run a bounded read/search workspace tool loop, pausing for approval on edits/commands."""
    state = AgentTurnState(
        default_provider="workspace_agent",
        default_key_label=workspace_root.name,
        extra_meta={"workspace_root": str(workspace_root)},
    )
    yield {"type": "workspace_status", "phase": "scan", "step": 0}
    user_latest = history[-1]["content"] if history else ""
    mentioned = await asyncio.to_thread(_extract_mentioned_files, workspace_root, user_latest, compact=compact)
    tree_snapshot = await asyncio.to_thread(
        list_workspace_tree, workspace_root,
        max_entries=(16 if mentioned else 32) if compact else 120, max_depth=1 if compact else 3,
    )

    skill_catalog = skill_registry.catalog(workspace_root) if skill_registry else []
    browser_tools, browser_prompt = describe_browser_tools_prompt(browser_manager, use_browser=use_browser)
    tools_desc = "Available read tools:\n" + describe_tools(
        *WORKSPACE_READ_TOOLS, *(("use_skill",) if skill_catalog else ())
    )
    tools_desc += browser_prompt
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

    initial_count = len(context_messages)
    if compact:
        max_steps = min(max_steps, 6)

    for ev in emit_mcp_notes(mcp, state):
        yield ev

    for step in range(1, max_steps + 1):
        final_step_nudge(
            context_messages,
            step=step,
            max_steps=max_steps,
            state=state,
            allow_mutations=allow_mutations,
            mutation_hint="`edit_file`/`write_file`/`run_command`",
        )
        yield {"type": "workspace_status", "phase": "model", "step": step}
        async for ev in invoke_llm_step(
            llm_runner, context_messages, state, compact=compact, initial_count=initial_count,
        ):
            yield ev

        if state.step_error:
            yield {"type": "error", "message": state.step_error}
            return

        step_reply = state.step_reply
        decision = _parse_workspace_tool_json(step_reply, extra_allowed=browser_tools)
        tool = str(decision.get("tool", "done")).strip().lower()

        if tool in WORKSPACE_READ_TOOLS:
            async for ev in run_workspace_read_step(
                tool=tool,
                decision=decision,
                workspace_root=workspace_root,
                step=step,
                step_reply=step_reply,
                context_messages=context_messages,
                state=state,
                compact=compact,
                emit_status=True,
            ):
                yield ev
            continue

        if tool == "use_skill" and skill_catalog:
            for ev in run_skill_step(
                skill_registry=skill_registry,
                decision=decision,
                workspace_root=workspace_root,
                step=step,
                step_reply=step_reply,
                context_messages=context_messages,
                state=state,
            ):
                yield ev
            continue

        if tool == "mcp":
            events, should_return = await run_mcp_step(
                mcp=mcp,
                decision=decision,
                conversation_id=conversation_id,
                allow_mutations=allow_mutations,
                workspace_root=workspace_root,
                step=step,
                step_reply=step_reply,
                context_messages=context_messages,
                state=state,
            )
            for ev in events:
                yield ev
            if should_return:
                return
            continue

        if use_browser and tool in browser_tools:
            for ev in await run_browser_research_step(
                tool=tool,
                decision=decision,
                browser_manager=browser_manager,
                step=step,
                step_reply=step_reply,
                context_messages=context_messages,
                state=state,
                compact=compact,
            ):
                yield ev
            continue

        if tool in ("write_file", "edit_file", "run_command"):
            if not allow_mutations:
                msg = (
                    f"Model requested mutating tool `{tool}`, which is blocked because this chat is in Read-Only mode."
                )
                yield {"type": "delta", "content": msg}
                yield state.done_event(msg, include_pending=False)
                return

            try:
                action = workspace_manager.propose_action(
                    conversation_id=conversation_id,
                    workspace_root=workspace_root,
                    tool_name=tool,
                    args={k: v for k, v in decision.items() if k not in ("tool", "reason")},
                    reason=str(decision.get("reason") or ""),
                )
                answer = (
                    f"{action['reason']}\n\n" if action["reason"] else ""
                ) + f"Proposed `{tool}` inside `{workspace_root.name}`. Review the preview below and click **Approve** to execute."
                for ev in propose_action_turn(
                    state,
                    step=step,
                    tool=tool,
                    action=action,
                    summary=f"Proposed `{tool}` (awaiting user approval)",
                    message=answer,
                ):
                    yield ev
                return
            except Exception as exc:
                context_messages.append({"role": "assistant", "content": step_reply})
                context_messages.append(
                    {"role": "user", "content": f"Tool error ({tool}): {exc}. Adjust or answer."}
                )
                continue

        final_answer = str(decision.get("answer") or step_reply).strip()
        yield {"type": "delta", "content": final_answer}
        yield state.done_event(final_answer)
        return

    fallback_summary = (
        f"فحصت {len(state.tool_trace)} خطوة في `{workspace_root.name}` ووصلت لحد القراءة. حدّد الملف أو المجلد اللي تحب أكمل فيه."
        if re.search("[\u0600-\u06ff]", user_latest)
        else f"Reached the read limit after {len(state.tool_trace)} steps in `{workspace_root.name}`. Ask about a specific file or directory."
    )
    yield {"type": "delta", "content": fallback_summary}
    yield state.done_event(fallback_summary)
