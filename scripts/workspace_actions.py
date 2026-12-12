"""Workspace history, persistent action queue and approval-gated operations."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any
import uuid

from command_runner import cancel_run, run_command_blocking
from workspace_files import (
    list_workspace_tree,
    preview_file_edit_diff,
    preview_file_write_diff,
    resolve_workspace_path,
    validate_workspace_root,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_COMMAND_TIMEOUT_S = 900


def get_workspace_state_path(project_root: Path | None = None) -> Path:
    data_dir = os.environ.get("SMARTCORE_DATA_DIR", "").strip()
    root = project_root or (Path(data_dir) if data_dir else PROJECT_ROOT)
    return root / ".smartcore" / "workspaces.json"


class WorkspaceManager:
    """Manage recent workspaces and human-approved write/command proposals."""

    def __init__(self, state_path: Path | None = None) -> None:
        self.state_path = state_path or get_workspace_state_path()
        self._recent_folders: list[str] = []
        self._actions: dict[str, dict[str, Any]] = {}
        self._load_state()

    def _load_state(self) -> dict[str, Any]:
        default_state: dict[str, Any] = {"recent_folders": [], "actions": {}}
        if not self.state_path.is_file():
            return default_state
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default_state
        if not isinstance(data, dict):
            return default_state
        actions = data.get("actions")
        if isinstance(actions, dict):
            self._actions = dict(actions)
        self._recent_folders = [
            str(p) for p in (data.get("recent_folders") or []) if str(p).strip()
        ]
        return {
            "recent_folders": list(self._recent_folders),
            "actions": self._actions,
        }

    def _save_state(self, recent: list[str] | None = None) -> None:
        if recent is not None:
            self._recent_folders = list(recent)[:10]
        trimmed_actions = dict(list(self._actions.items())[-60:])
        self._actions = trimmed_actions
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(
            json.dumps(
                {
                    "recent_folders": self._recent_folders[:10],
                    "actions": trimmed_actions,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )

    def recent_folders(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for raw in self._recent_folders:
            p = Path(raw)
            items.append({"path": raw, "name": p.name or raw, "exists": p.is_dir()})
        return items

    def register_folder(self, raw_path: str) -> dict[str, Any]:
        root = validate_workspace_root(raw_path)
        current = [
            f
            for f in self._recent_folders
            if os.path.normcase(f) != os.path.normcase(str(root))
        ]
        updated = [str(root), *current][:10]
        self._save_state(updated)
        tree = list_workspace_tree(root)
        return {**tree, "recent_folders": self.recent_folders()}

    def list_actions(self, *, conversation_id: str | None = None) -> list[dict[str, Any]]:
        items = list(self._actions.values())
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
        workspace_root: Path,
        tool_name: str,
        args: dict[str, Any],
        reason: str = "",
    ) -> dict[str, Any]:
        action_id = uuid.uuid4().hex[:12]
        now = datetime.now(timezone.utc).isoformat()
        preview = ""

        if tool_name == "write_file":
            rel_path = str(args.get("path") or "").strip()
            content = str(args.get("content") or "")
            preview = preview_file_write_diff(workspace_root, rel_path, content)
        elif tool_name == "edit_file":
            rel_path = str(args.get("path") or "").strip()
            target_text = str(args.get("target") or "")
            replacement = str(args.get("replacement") or "")
            _, preview = preview_file_edit_diff(
                workspace_root, rel_path, target_text, replacement
            )
        elif tool_name == "run_command":
            cmd = str(args.get("command") or "").strip()
            if not cmd:
                raise ValueError("Command cannot be empty.")
            preview = f"$ {cmd}\n# cwd: {workspace_root}"
        else:
            raise ValueError(f"Unsupported mutating workspace tool: {tool_name!r}")

        action = {
            "id": action_id,
            "conversation_id": conversation_id,
            "workspace_root": str(workspace_root),
            "tool": tool_name,
            "args": args,
            "reason": reason,
            "preview": preview,
            "status": "pending",
            "output": "",
            "error": "",
            "created_at": now,
            "updated_at": now,
        }
        self._actions[action_id] = action
        self._save_state()
        return action

    async def approve_action(self, action_id: str) -> dict[str, Any]:
        action = self._actions.get(action_id)
        if action is None:
            raise ValueError(f"Workspace action {action_id!r} not found.")
        if action["status"] != "pending":
            raise ValueError(f"Workspace action is already {action['status']}.")
        # Claim the action before the first await so a concurrent approve of the
        # same id sees a non-pending status and cannot execute it a second time.
        action["status"] = "running"

        try:
            root = validate_workspace_root(str(action["workspace_root"]))
            tool_name = str(action["tool"])
            args = dict(action.get("args") or {})

            if tool_name == "write_file":
                rel_path = str(args.get("path") or "")
                content = str(args.get("content") or "")
                target = resolve_workspace_path(root, rel_path)
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.is_file() and b"\r\n" in target.read_bytes()[:65536]:
                    # Keep the existing file's CRLF convention.
                    content = content.replace("\r\n", "\n").replace("\n", "\r\n")
                # Write bytes verbatim: text mode would translate newlines per-OS.
                target.write_bytes(content.encode("utf-8"))
                action["status"] = "executed"
                action["output"] = f"Wrote {len(content)} characters to {target.relative_to(root).as_posix()}."
            elif tool_name == "edit_file":
                rel_path = str(args.get("path") or "")
                updated, _ = preview_file_edit_diff(
                    root,
                    rel_path,
                    str(args.get("target") or ""),
                    str(args.get("replacement") or ""),
                )
                target = resolve_workspace_path(root, rel_path)
                target.write_bytes(updated.encode("utf-8"))
                action["status"] = "executed"
                action["output"] = f"Edited {target.relative_to(root).as_posix()} cleanly."
            elif tool_name == "run_command":
                cmd = str(args.get("command") or "").strip()
                # Streamed live to the UI via command_runner and cancellable, so
                # long builds/tests get a generous budget instead of 30 seconds.
                result = await asyncio.to_thread(
                    run_command_blocking,
                    cmd,
                    cwd=root,
                    shell=True,
                    timeout_s=WORKSPACE_COMMAND_TIMEOUT_S,
                    run_id=action_id,
                )
                out = result.combined()
                code = result.returncode
                if result.cancelled:
                    action["status"] = "cancelled"
                    action["output"] = f"Cancelled by user after {result.duration_s}s\n{out}".strip()
                    action["error"] = "Command was cancelled by the user."
                elif result.timed_out:
                    action["status"] = "failed"
                    action["output"] = f"Timed out after {round(result.duration_s)}s\n{out}".strip()
                    action["error"] = f"Command timed out after {WORKSPACE_COMMAND_TIMEOUT_S} seconds."
                else:
                    action["status"] = "executed" if code == 0 else "failed"
                    action["output"] = f"Exit code {code}\n{out}".strip()
                    if code != 0:
                        action["error"] = f"Command exited with code {code}."
            else:
                raise ValueError(f"Unknown action tool {tool_name!r}")
        except Exception as exc:
            action["status"] = "failed"
            action["error"] = str(exc)

        action["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save_state()
        return dict(action)

    def cancel_action(self, action_id: str) -> dict[str, Any]:
        """Stop a running approved command; approve_action records the final state."""
        action = self._actions.get(action_id)
        if action is None:
            raise ValueError(f"Workspace action {action_id!r} not found.")
        if action["status"] != "running" or not cancel_run(action_id):
            raise ValueError(f"Workspace action is not a running command (status: {action['status']}).")
        return {**action, "cancel_requested": True}

    def reject_action(self, action_id: str) -> dict[str, Any]:
        action = self._actions.get(action_id)
        if action is None:
            raise ValueError(f"Workspace action {action_id!r} not found.")
        if action["status"] != "pending":
            raise ValueError(f"Workspace action is already {action['status']}.")
        action["status"] = "rejected"
        action["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save_state()
        return dict(action)
