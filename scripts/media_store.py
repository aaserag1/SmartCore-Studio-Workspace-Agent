#!/usr/bin/env python3
"""SQLite-backed local media gallery store and path helpers for SmartCore Studio."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
from typing import Any
import uuid

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_MEDIA_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS media_assets (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    prompt TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    status TEXT NOT NULL,
    file_name TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT '',
    aspect_ratio TEXT NOT NULL DEFAULT '1:1',
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    key_label TEXT NOT NULL DEFAULT '',
    operation_name TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_media_assets_kind_created
    ON media_assets(kind, created_at DESC);
"""

_MIME_EXTENSIONS: tuple[tuple[str, str], ...] = (
    ("jpeg", ".jpg"),
    ("jpg", ".jpg"),
    ("webp", ".webp"),
    ("png", ".png"),
    ("mp4", ".mp4"),
)

__all__ = [
    "PROJECT_ROOT",
    "_MEDIA_SCHEMA_SQL",
    "_MIME_EXTENSIONS",
    "get_media_root",
    "get_media_db_path",
    "MediaStore",
    "_ext_for_mime",
]


def get_media_root(base_dir: Path | None = None) -> Path:
    """Return and ensure the local media asset directory."""
    data_dir = os.environ.get("SMARTCORE_DATA_DIR", "").strip()
    root = base_dir or (Path(data_dir) if data_dir else PROJECT_ROOT)
    target = root / ".smartcore" / "media"
    target.mkdir(parents=True, exist_ok=True)
    return target


def get_media_db_path(base_dir: Path | None = None) -> Path:
    """Resolve the SQLite database path for media asset metadata."""
    override = os.environ.get("SMARTCORE_MEDIA_DB", "").strip()
    if override:
        return Path(override)
    data_dir = os.environ.get("SMARTCORE_DATA_DIR", "").strip()
    root = base_dir or (Path(data_dir) if data_dir else PROJECT_ROOT)
    return root / ".smartcore" / "media.db"


class MediaStore:
    """SQLite-backed metadata store for generated images and videos."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or get_media_db_path()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            with conn:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.executescript(_MEDIA_SCHEMA_SQL)

    def fail_interrupted_jobs(self) -> int:
        """Mark jobs left queued/running by a previous Studio process as failed.

        Their polling tasks died with that process (and fal status URLs are not
        persisted, so they cannot be resumed); without this the UI polls forever.
        """
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as conn:
            with conn:
                cur = conn.execute(
                    "UPDATE media_assets SET status = 'failed', error = ?, updated_at = ? "
                    "WHERE status IN ('queued', 'running')",
                    ("Interrupted: SmartCore Studio closed before the job finished.", now),
                )
                return cur.rowcount

    def _format_row(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        folder = "images" if item["kind"] == "image" else "videos"
        item["file_url"] = (
            f"/api/media/files/{folder}/{item['file_name']}"
            if item.get("file_name")
            else ""
        )
        return item

    def list_assets(self, *, kind: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """List stored media assets, optionally filtered by kind."""
        with closing(self._connect()) as conn:
            if kind:
                rows = conn.execute(
                    "SELECT * FROM media_assets WHERE kind = ? ORDER BY created_at DESC LIMIT ?",
                    (kind, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM media_assets ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [self._format_row(r) for r in rows]

    def get_asset(self, asset_id: str) -> dict[str, Any] | None:
        """Fetch a single media asset record by ID."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM media_assets WHERE id = ?", (asset_id,)
            ).fetchone()
        return self._format_row(row) if row else None

    def create_asset(
        self,
        *,
        kind: str,
        prompt: str,
        provider: str,
        model: str,
        status: str,
        aspect_ratio: str = "1:1",
        duration_seconds: int = 0,
        key_label: str = "",
        file_name: str = "",
        mime_type: str = "",
        operation_name: str = "",
        error: str = "",
    ) -> dict[str, Any]:
        """Insert and return a new media asset record."""
        asset_id = uuid.uuid4().hex[:12]
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO media_assets (
                        id, kind, prompt, provider, model, status,
                        file_name, mime_type, aspect_ratio, duration_seconds,
                        key_label, operation_name, error, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        asset_id,
                        kind,
                        prompt,
                        provider,
                        model,
                        status,
                        file_name,
                        mime_type,
                        aspect_ratio,
                        duration_seconds,
                        key_label,
                        operation_name,
                        error,
                        now,
                        now,
                    ),
                )
        created = self.get_asset(asset_id)
        assert created is not None
        return created

    def update_asset(self, asset_id: str, **fields: Any) -> dict[str, Any] | None:
        """Update allowed metadata fields on an existing media asset."""
        if not fields:
            return self.get_asset(asset_id)
        allowed = {
            "status",
            "file_name",
            "mime_type",
            "provider",
            "model",
            "key_label",
            "operation_name",
            "error",
        }
        pairs = [(k, v) for k, v in fields.items() if k in allowed]
        if not pairs:
            return self.get_asset(asset_id)
        pairs.append(("updated_at", datetime.now(timezone.utc).isoformat()))
        set_clause = ", ".join(f"{k} = ?" for k, _ in pairs)
        values = [v for _, v in pairs] + [asset_id]
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(f"UPDATE media_assets SET {set_clause} WHERE id = ?", values)
        return self.get_asset(asset_id)


def _ext_for_mime(mime_type: str, default: str) -> str:
    """Return a file extension matching a MIME type, or default."""
    lower = mime_type.lower()
    for token, ext in _MIME_EXTENSIONS:
        if token in lower:
            return ext
    return default
