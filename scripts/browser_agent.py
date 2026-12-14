#!/usr/bin/env python3
"""Playwright browser automation and AI web-task runner for SmartCore Studio."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, AsyncIterator, Callable, Mapping

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agent_protocol import (  # noqa: E402
    BROWSER_TOOLS, TOOL_JSON_FORMAT_RULE, ChatInputMessage, describe_tools, parse_tool_json,
)
from browser_paths import (  # noqa: E402
    PROJECT_ROOT, avalidate_agent_browser_url, get_browser_media_dir, get_browser_profile_dir,
    validate_browser_url,
)
from browser_session import BrowserSessionManager  # noqa: E402
from chat_engine import stream_chat_completion  # noqa: E402

__all__ = [
    "PROJECT_ROOT", "BrowserSessionManager", "get_browser_media_dir",
    "get_browser_profile_dir", "validate_browser_url", "run_ai_browser_task",
]


def _parse_agent_json(raw_text: str) -> dict[str, Any]:
    parsed = parse_tool_json(raw_text, allowed=BROWSER_TOOLS)
    return {**parsed, "action": parsed["tool"]}


async def _browser_action(
    browser: BrowserSessionManager,
    method_name: str,
    *args: Any,
    restrict_agent_urls: bool,
    **kwargs: Any,
) -> dict[str, Any]:
    if restrict_agent_urls and isinstance(browser, BrowserSessionManager):
        kwargs["restrict_agent_urls"] = True
    return await getattr(browser, method_name)(*args, **kwargs)


async def _ensure_safe_browser_state_url(state: Mapping[str, Any], *, allow_empty: bool = False) -> str:
    state_url = str(state.get("url") or "").strip()
    if not state_url:
        if allow_empty:
            return ""
        raise ValueError("Browser action produced no URL.")
    return await avalidate_agent_browser_url(state_url)


async def run_ai_browser_task(
    *,
    browser: BrowserSessionManager,
    config_path: Path,
    environ: Mapping[str, str],
    task: str,
    model: str = "smart-core",
    start_url: str | None = None,
    headless: bool = True,
    max_steps: int = 5,
    gateway_url: str | None = None,
    master_key: str = "",
    llm_runner: Callable[[list[ChatInputMessage]], AsyncIterator[dict[str, Any]]] | None = None,
    restrict_agent_urls: bool = False,
) -> dict[str, Any]:
    """Execute a bounded LLM-guided browser automation workflow."""
    steps_log: list[dict[str, Any]] = []
    if start_url and start_url.strip():
        target_start = start_url.strip()
        if restrict_agent_urls:
            target_start = await avalidate_agent_browser_url(target_start)
        state = await _browser_action(
            browser, "navigate", target_start, headless=headless, restrict_agent_urls=restrict_agent_urls,
        )
        if restrict_agent_urls:
            await _ensure_safe_browser_state_url(state, allow_empty=False)
        steps_log.append(
            {
                "step": 0,
                "action": "navigate",
                "target": state["url"],
                "title": state["title"],
                "screenshot_url": state["screenshot_url"],
            }
        )
    else:
        state = (
            browser.status(restrict_agent_urls=True)
            if restrict_agent_urls and isinstance(browser, BrowserSessionManager)
            else browser.status()
        )
        if restrict_agent_urls:
            await _ensure_safe_browser_state_url(state, allow_empty=True)

    system_prompt = (
        "You are SmartCore Browser Agent. Given a user task and the current browser page state, "
        f"{TOOL_JSON_FORMAT_RULE} The object must match one of these tools:\n"
        + describe_tools(*BROWSER_TOOLS)
        + "\nNever invent unvisited page contents. Prefer 'done' once you have enough information."
    )

    final_answer = ""
    last_meta: dict[str, Any] = {
        "model_used": model,
        "provider": "playwright",
        "key_label": state.get("engine", "browser") or "browser",
        "is_fallback": False,
    }
    for step_num in range(1, max_steps + 1):
        observation = {
            "url": state.get("url", ""),
            "title": state.get("title", ""),
            "text_excerpt": state.get("text_excerpt", "")[:2200],
            "links": state.get("links", [])[:10],
            "inputs": state.get("inputs", [])[:10],
        }
        messages: list[ChatInputMessage] = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": (
                    f"Task: {task}\n\n"
                    f"Current browser state:\n{json.dumps(observation, ensure_ascii=False)}"
                ),
            },
        ]

        llm_reply = ""
        llm_error = ""
        event_stream = (
            llm_runner(messages)
            if llm_runner is not None
            else stream_chat_completion(
                config_path=config_path,
                environ=environ,
                messages=messages,
                requested_model=model,
                gateway_url=gateway_url,
                master_key=master_key,
                temperature=0.1,
            )
        )
        async for ev in event_stream:
            if ev["type"] == "meta":
                last_meta = {
                    "model_used": str(ev.get("model_used") or model),
                    "provider": str(ev.get("provider") or "playwright"),
                    "key_label": str(ev.get("key_label") or state.get("engine", "browser") or "browser"),
                    "is_fallback": bool(ev.get("is_fallback", False)),
                }
            elif ev["type"] == "done":
                llm_reply = str(ev["content"])
            elif ev["type"] == "error":
                llm_error = str(ev["message"])

        if llm_error:
            raise RuntimeError(llm_error)

        decision = _parse_agent_json(llm_reply)
        action = str(decision.get("action", "done")).lower()

        if action == "navigate" and decision.get("url"):
            target_url = str(decision["url"])
            if restrict_agent_urls:
                target_url = await avalidate_agent_browser_url(target_url)
            state = await _browser_action(
                browser, "navigate", target_url, headless=headless, restrict_agent_urls=restrict_agent_urls,
            )
            if restrict_agent_urls:
                await _ensure_safe_browser_state_url(state, allow_empty=False)
            steps_log.append(
                {
                    "step": step_num,
                    "action": "navigate",
                    "target": state["url"],
                    "reason": str(decision.get("reason", "")),
                    "screenshot_url": state["screenshot_url"],
                }
            )
        elif action == "click" and decision.get("selector"):
            if restrict_agent_urls:
                await _ensure_safe_browser_state_url(state, allow_empty=False)
            state = await _browser_action(
                browser, "click", str(decision["selector"]), restrict_agent_urls=restrict_agent_urls,
            )
            if restrict_agent_urls:
                await _ensure_safe_browser_state_url(state, allow_empty=False)
            steps_log.append(
                {
                    "step": step_num,
                    "action": "click",
                    "target": str(decision["selector"]),
                    "reason": str(decision.get("reason", "")),
                    "screenshot_url": state["screenshot_url"],
                }
            )
        elif action == "fill" and decision.get("selector"):
            if restrict_agent_urls:
                await _ensure_safe_browser_state_url(state, allow_empty=False)
            state = await _browser_action(
                browser,
                "fill",
                str(decision["selector"]),
                str(decision.get("value", "")),
                submit=bool(decision.get("submit", False)),
                restrict_agent_urls=restrict_agent_urls,
            )
            if restrict_agent_urls:
                await _ensure_safe_browser_state_url(state, allow_empty=False)
            steps_log.append(
                {
                    "step": step_num,
                    "action": "fill",
                    "target": str(decision["selector"]),
                    "reason": str(decision.get("reason", "")),
                    "screenshot_url": state["screenshot_url"],
                }
            )
        else:
            final_answer = str(decision.get("answer") or llm_reply).strip()
            steps_log.append(
                {
                    "step": step_num,
                    "action": "done",
                    "target": state.get("url", ""),
                    "screenshot_url": state.get("screenshot_url", ""),
                }
            )
            break

    if not final_answer:
        final_answer = (
            f"Completed {len(steps_log)} browser step(s) on {state.get('url', '')}.\n\n"
            f"Observed text:\n{state.get('text_excerpt', '')[:800]}"
        )

    return {
        "answer": final_answer,
        "state": state,
        "steps": steps_log,
        "meta": last_meta,
    }
