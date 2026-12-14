#!/usr/bin/env python3
"""SQLite-backed local conversation and message persistence for SmartCore Studio."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any
import uuid

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHAT_DB = PROJECT_ROOT / ".smartcore" / "chat.db"

_CHAT_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    model TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    model_requested TEXT NOT NULL DEFAULT '',
    model_used TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    key_label TEXT NOT NULL DEFAULT '',
    is_fallback INTEGER NOT NULL DEFAULT 0,
    latency_ms REAL NOT NULL DEFAULT 0.0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation
    ON messages(conversation_id, created_at);
"""

__all__ = [
    "SCRIPTS_DIR",
    "PROJECT_ROOT",
    "DEFAULT_CHAT_DB",
    "_CHAT_SCHEMA_SQL",
    "get_chat_db_path",
    "ChatStore",
]


def get_chat_db_path() -> Path:
    """Resolve the local SQLite chat history database path."""
    override = os.environ.get("SMARTCORE_CHAT_DB", "").strip()
    if override:
        return Path(override)
    data_dir = os.environ.get("SMARTCORE_DATA_DIR", "").strip()
    base = Path(data_dir) if data_dir else PROJECT_ROOT
    return base / ".smartcore" / "chat.db"


class ChatStore:
    """SQLite-backed local conversation and message store."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or get_chat_db_path()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            with conn:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.executescript(_CHAT_SCHEMA_SQL)
                cols = {
                    row["name"]
                    for row in conn.execute("PRAGMA table_info(messages)").fetchall()
                }
                if "meta_json" not in cols:
                    conn.execute(
                        "ALTER TABLE messages ADD COLUMN meta_json TEXT NOT NULL DEFAULT '{}'"
                    )

    def list_conversations(self) -> list[dict[str, Any]]:
        """Return all conversations ordered by most recently updated."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT c.id, c.title, c.model, c.created_at, c.updated_at,
                       COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                GROUP BY c.id
                ORDER BY c.updated_at DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def create_conversation(
        self, *, title: str = "New Chat", model: str = "smart-core"
    ) -> dict[str, Any]:
        """Create and persist a new conversation record."""
        now = datetime.now(timezone.utc).isoformat()
        conv_id = uuid.uuid4().hex[:12]
        clean_title = title.strip() or "New Chat"
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO conversations (id, title, model, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (conv_id, clean_title, model, now, now),
                )
        return {
            "id": conv_id,
            "title": clean_title,
            "model": model,
            "created_at": now,
            "updated_at": now,
            "message_count": 0,
        }

    def get_conversation(self, conv_id: str) -> dict[str, Any] | None:
        """Fetch a single conversation with its ordered messages and parsed metadata."""
        with closing(self._connect()) as conn:
            conv = conn.execute(
                "SELECT id, title, model, created_at, updated_at FROM conversations WHERE id = ?",
                (conv_id,),
            ).fetchone()
            if conv is None:
                return None
            messages = conn.execute(
                """
                SELECT id, conversation_id, role, content, model_requested,
                       model_used, provider, key_label, is_fallback,
                       latency_ms, total_tokens, meta_json, created_at
                FROM messages
                WHERE conversation_id = ?
                ORDER BY created_at ASC, rowid ASC
                """,
                (conv_id,),
            ).fetchall()
        result = dict(conv)
        parsed_msgs: list[dict[str, Any]] = []
        for row in messages:
            item = dict(row)
            raw_meta = item.pop("meta_json", "{}") or "{}"
            try:
                parsed_meta = json.loads(raw_meta)
            except (json.JSONDecodeError, TypeError):
                parsed_meta = {}
            item["meta"] = parsed_meta if isinstance(parsed_meta, dict) else {}
            parsed_msgs.append(item)
        result["messages"] = parsed_msgs
        return result

    def update_conversation(
        self, conv_id: str, *, title: str | None = None, model: str | None = None
    ) -> bool:
        """Update title and/or model for an existing conversation."""
        fields: list[str] = []
        values: list[Any] = []
        if title is not None:
            fields.append("title = ?")
            values.append(title.strip() or "New Chat")
        if model is not None:
            fields.append("model = ?")
            values.append(model)
        if not fields:
            return False
        fields.append("updated_at = ?")
        values.append(datetime.now(timezone.utc).isoformat())
        values.append(conv_id)
        with closing(self._connect()) as conn:
            with conn:
                cur = conn.execute(
                    f"UPDATE conversations SET {', '.join(fields)} WHERE id = ?",
                    values,
                )
                return cur.rowcount > 0

    def delete_conversation(self, conv_id: str) -> bool:
        """Delete a conversation and its cascaded messages."""
        with closing(self._connect()) as conn:
            with conn:
                cur = conn.execute(
                    "DELETE FROM conversations WHERE id = ?", (conv_id,)
                )
                return cur.rowcount > 0

    def add_message(
        self,
        conv_id: str,
        *,
        role: str,
        content: str,
        model_requested: str = "",
        model_used: str = "",
        provider: str = "",
        key_label: str = "",
        is_fallback: bool = False,
        latency_ms: float = 0.0,
        total_tokens: int = 0,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Insert a message into a conversation and bump its updated_at timestamp."""
        now = datetime.now(timezone.utc).isoformat()
        msg_id = uuid.uuid4().hex[:14]
        meta_obj = meta if isinstance(meta, dict) else {}
        meta_raw = json.dumps(meta_obj, ensure_ascii=False)
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO messages (
                        id, conversation_id, role, content, model_requested,
                        model_used, provider, key_label, is_fallback,
                        latency_ms, total_tokens, meta_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        msg_id,
                        conv_id,
                        role,
                        content,
                        model_requested,
                        model_used,
                        provider,
                        key_label,
                        int(bool(is_fallback)),
                        round(latency_ms, 1),
                        int(total_tokens),
                        meta_raw,
                        now,
                    ),
                )
                conn.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (now, conv_id),
                )
        return {
            "id": msg_id,
            "conversation_id": conv_id,
            "role": role,
            "content": content,
            "model_requested": model_requested,
            "model_used": model_used,
            "provider": provider,
            "key_label": key_label,
            "is_fallback": int(bool(is_fallback)),
            "latency_ms": round(latency_ms, 1),
            "total_tokens": int(total_tokens),
            "meta": meta_obj,
            "created_at": now,
        }
