#!/usr/bin/env python3
"""Playwright browser automation and AI web-task runner for SmartCore Studio."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Mapping

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agent_protocol import BROWSER_TOOLS, TOOL_JSON_FORMAT_RULE, describe_tools, parse_tool_json  # noqa: E402
from browser_paths import PROJECT_ROOT, get_browser_media_dir, get_browser_profile_dir, validate_browser_url  # noqa: E402
from browser_session import BrowserSessionManager  # noqa: E402
from chat_engine import stream_chat_completion  # noqa: E402

__all__ = [
    "PROJECT_ROOT", "BrowserSessionManager", "get_browser_media_dir",
    "get_browser_profile_dir", "validate_browser_url", "run_ai_browser_task",
]


def _parse_agent_json(raw_text: str) -> dict[str, Any]:
    parsed = parse_tool_json(raw_text, allowed=BROWSER_TOOLS)
    return {**parsed, "action": parsed["tool"]}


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
) -> dict[str, Any]:
    """Execute a bounded LLM-guided browser automation workflow."""
    steps_log: list[dict[str, Any]] = []
    if start_url and start_url.strip():
        state = await browser.navigate(start_url.strip(), headless=headless)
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
        state = browser.status()

    system_prompt = (
        "You are SmartCore Browser Agent. Given a user task and the current browser page state, "
        f"{TOOL_JSON_FORMAT_RULE} The object must match one of these tools:\n"
        + describe_tools(*BROWSER_TOOLS)
        + "\nNever invent unvisited page contents. Prefer 'done' once you have enough information."
    )

    final_answer = ""
    for step_num in range(1, max_steps + 1):
        observation = {
            "url": state.get("url", ""),
            "title": state.get("title", ""),
            "text_excerpt": state.get("text_excerpt", "")[:2200],
            "links": state.get("links", [])[:10],
            "inputs": state.get("inputs", [])[:10],
        }
        messages = [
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
        async for ev in stream_chat_completion(
            config_path=config_path,
            environ=environ,
            messages=messages,
            requested_model=model,
            gateway_url=gateway_url,
            master_key=master_key,
            temperature=0.1,
        ):
            if ev["type"] == "done":
                llm_reply = str(ev["content"])
            elif ev["type"] == "error":
                llm_error = str(ev["message"])

        if llm_error:
            raise RuntimeError(llm_error)

        decision = _parse_agent_json(llm_reply)
        action = str(decision.get("action", "done")).lower()

        if action == "navigate" and decision.get("url"):
            state = await browser.navigate(str(decision["url"]), headless=headless)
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
            state = await browser.click(str(decision["selector"]))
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
            state = await browser.fill(
                str(decision["selector"]),
                str(decision.get("value", "")),
                submit=bool(decision.get("submit", False)),
            )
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
    }
