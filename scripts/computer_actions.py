"""Computer action persistence, approvals, execution and cancellation."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
from typing import Any, Callable
import uuid

from command_runner import CommandCancelledError, cancel_run
from computer_commands import assess_terminal_risk, launch_application_or_target, run_terminal_command
from computer_desktop import perform_keyboard_action, perform_mouse_action


def get_computer_state_path(project_root: Path | None = None) -> Path:
    base = project_root or Path(os.environ.get("SMARTCORE_DATA_DIR") or Path.cwd())
    return base / ".smartcore" / "computer_actions.json"


class ComputerUseManager:
    """Manages approval-gated OS actions, previews, execution, and persistent history."""

    def __init__(self, state_path: Path, media_root: Path) -> None:
        self.state_path = state_path
        self.media_root = media_root
        self._lock = threading.Lock()
        self._actions: dict[str, dict[str, Any]] = {}
        self._load_state()

    def _load_state(self) -> None:
        if not self.state_path.is_file():
            return
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception:
            return
        actions = data.get("actions", [])
        if isinstance(actions, list):
            for act in actions:
                if isinstance(act, dict) and act.get("id"):
                    self._actions[str(act["id"])] = act

    def _save_state(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"actions": list(self._actions.values())[-120:]}
        self.state_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def list_actions(
        self,
        *,
        conversation_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._actions.values())
            if conversation_id:
                items = [a for a in items if a.get("conversation_id") == conversation_id]
            return sorted(items, key=lambda x: str(x.get("created_at", "")), reverse=True)[:limit]

    def get_action(self, action_id: str) -> dict[str, Any] | None:
        with self._lock:
            item = self._actions.get(action_id)
            return dict(item) if item else None

    def _build_preview(self, tool_name: str, args: dict[str, Any]) -> tuple[str, str]:
        risk = "normal"
        if tool_name == "run_terminal":
            cmd = str(args.get("command") or "").strip()
            cwd = str(args.get("cwd") or "").strip()
            risk = assess_terminal_risk(cmd)
            prefix = f"[cwd: {cwd}]\n" if cwd else ""
            banner = "[HIGH RISK COMMAND - REVIEW CAREFULLY]\n" if risk == "high" else ""
            return f"{banner}{prefix}$ {cmd}", risk

        if tool_name == "open_app":
            parts = []
            if args.get("app"):
                parts.append(f"app={args['app']}")
            if args.get("path"):
                parts.append(f"path={args['path']}")
            if args.get("url"):
                parts.append(f"url={args['url']}")
            raw_args = args.get("args")
            if isinstance(raw_args, list) and raw_args:
                rendered_args = " ".join(str(a) for a in raw_args if str(a).strip())
                if rendered_args:
                    parts.append(f"args={rendered_args}")
                    if assess_terminal_risk(f"{args.get('app') or ''} {rendered_args}") == "high":
                        risk = "high"
            preview_text = "Launch " + (", ".join(parts) or "target")
            if risk == "high":
                preview_text = f"[HIGH RISK COMMAND - REVIEW CAREFULLY]\n{preview_text}"
            return preview_text, risk

        if tool_name == "mouse_action":
            act = str(args.get("action") or "click")
            x = int(args.get("x") or 0)
            y = int(args.get("y") or 0)
            btn = str(args.get("button") or "left")
            return f"Mouse {act} ({btn}) at screen ({x}, {y})", risk

        if tool_name == "keyboard_action":
            bits = []
            if args.get("text"):
                bits.append(f"Type text ({len(str(args['text']))} chars): {str(args['text'])[:80]!r}")
            if args.get("keys"):
                bits.append(f"Hotkey: {args['keys']}")
            return " | ".join(bits) or "Keyboard input", risk

        raise ValueError(f"Unsupported computer tool: {tool_name!r}")

    def propose_action(
        self,
        *,
        conversation_id: str,
        tool_name: str,
        args: dict[str, Any],
        reason: str = "",
    ) -> dict[str, Any]:
        preview, risk = self._build_preview(tool_name, args)
        action_id = f"pc_{uuid.uuid4().hex[:10]}"
        now = datetime.now(timezone.utc).isoformat()
        record = {
            "id": action_id,
            "scope": "computer",
            "conversation_id": conversation_id,
            "workspace_root": str(args.get("cwd") or "PC"),
            "tool": tool_name,
            "args": args,
            "reason": reason.strip(),
            "preview": preview,
            "risk_level": risk,
            "status": "pending",
            "output": "",
            "error": "",
            "screenshot_url": "",
            "created_at": now,
            "updated_at": now,
        }
        with self._lock:
            self._actions[action_id] = record
            self._save_state()
            return dict(record)

    def _run_tool_sync(self, tool_name: str, args: dict[str, Any], run_id: str | None = None) -> str:
        if tool_name == "run_terminal":
            res = run_terminal_command(
                str(args.get("command") or ""),
                cwd=args.get("cwd"),
                timeout_s=int(args.get("timeout_s") or 25),
                run_id=run_id,
            )
            return f"[exit={res['returncode']} | cwd={res['cwd']}]\n{res['output']}"
        if tool_name == "open_app":
            res = launch_application_or_target(
                app=args.get("app"),
                path=args.get("path"),
                url=args.get("url"),
                args=args.get("args") if isinstance(args.get("args"), list) else None,
            )
            return json.dumps(res, ensure_ascii=False)
        if tool_name == "mouse_action":
            res = perform_mouse_action(
                action=str(args.get("action") or "click"),
                x=int(args.get("x") or 0),
                y=int(args.get("y") or 0),
                button=str(args.get("button") or "left"),
                scroll_delta=int(args.get("scroll_delta") or 0),
            )
            return json.dumps(res, ensure_ascii=False)
        if tool_name == "keyboard_action":
            res = perform_keyboard_action(
                text=args.get("text"),
                keys=args.get("keys"),
            )
            return json.dumps(res, ensure_ascii=False)
        raise ValueError(f"Unknown computer tool: {tool_name}")

    async def approve_action(
        self,
        action_id: str,
        *,
        executor: Callable[[str, dict[str, Any]], str] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            action = self._actions.get(action_id)
            if action is None:
                raise ValueError(f"Computer action {action_id!r} not found.")
            if action["status"] != "pending":
                raise ValueError(f"Computer action is already {action['status']}.")
            tool_name = str(action["tool"])
            args = dict(action["args"])
            # Claim under the lock so a concurrent approve cannot run it again.
            action["status"] = "running"

        try:
            if executor is not None:
                output = await asyncio.to_thread(executor, tool_name, args)
            else:
                output = await asyncio.to_thread(self._run_tool_sync, tool_name, args, action_id)
            status = "executed"
            err = ""
        except CommandCancelledError as exc:
            output = exc.output
            status = "cancelled"
            err = str(exc)
        except Exception as exc:
            output = str(getattr(exc, "output", "") or "")
            status = "failed"
            err = f"{type(exc).__name__}: {exc}"

        with self._lock:
            action = self._actions[action_id]
            action["status"] = status
            action["output"] = output
            action["error"] = err
            action["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._save_state()
            return dict(action)

    def cancel_action(self, action_id: str) -> dict[str, Any]:
        """Stop a running approved terminal command; approve_action records the result."""
        with self._lock:
            action = self._actions.get(action_id)
            if action is None:
                raise ValueError(f"Computer action {action_id!r} not found.")
            status = action["status"]
            snapshot = dict(action)
        if status != "running" or not cancel_run(action_id):
            raise ValueError(f"Computer action is not a running command (status: {status}).")
        return {**snapshot, "cancel_requested": True}

    def reject_action(self, action_id: str) -> dict[str, Any]:
        with self._lock:
            action = self._actions.get(action_id)
            if action is None:
                raise ValueError(f"Computer action {action_id!r} not found.")
            if action["status"] != "pending":
                raise ValueError(f"Computer action is already {action['status']}.")
            action["status"] = "rejected"
            action["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._save_state()
            return dict(action)

    async def execute_direct(
        self,
        *,
        tool_name: str,
        args: dict[str, Any],
        reason: str = "Manual Studio trigger",
    ) -> dict[str, Any]:
        """Execute a direct user-initiated trigger from the Computer Control Studio tab."""
        proposed = self.propose_action(
            conversation_id="studio_computer_console",
            tool_name=tool_name,
            args=args,
            reason=reason,
        )
        return await self.approve_action(proposed["id"])
