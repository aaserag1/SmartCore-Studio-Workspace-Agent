"""Local routing signals. No prompts, responses or credentials are stored here."""
from __future__ import annotations

from contextlib import closing, contextmanager
from email.utils import parsedate_to_datetime
from pathlib import Path
import sqlite3
import time

from metrics_callback import get_stats_db_path


def retry_seconds(header: str, default: int = 60) -> float:
    try:
        seconds = int(header)
    except (ValueError, TypeError):
        try:
            seconds = parsedate_to_datetime(header).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            seconds = default
    return min(86400, max(1, seconds))


class FreeState:
    def __init__(self, path: Path | None = None):
        self.path = path or get_stats_db_path()

    @contextmanager
    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=3)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS free_performance(
                    model TEXT, task TEXT, success REAL, latency REAL, PRIMARY KEY(model, task));
                CREATE TABLE IF NOT EXISTS free_feedback(
                    message_id TEXT PRIMARY KEY, model TEXT, task TEXT, rating INTEGER);
                CREATE TABLE IF NOT EXISTS free_cooldown(
                    scope TEXT PRIMARY KEY, expires REAL);
            """)
            yield db

    def scores(self, task: str) -> tuple[dict[str, float], dict[str, int]]:
        now = time.time()
        with self.connect() as db:
            scores = {
                model: 4 * (success - 0.75) - min(2, latency / 15000)
                for model, success, latency in db.execute(
                    "SELECT model, success, latency FROM free_performance WHERE task=?", (task,))
            }
            for model, rating in db.execute(
                "SELECT model, SUM(rating) * 4.0 / (COUNT(*) + 2) FROM free_feedback WHERE task=? GROUP BY model",
                (task,),
            ):
                scores[model] = scores.get(model, 0) + rating
            cooldowns = {scope: int(expires - now) + 1 for scope, expires in db.execute(
                "SELECT scope, expires FROM free_cooldown WHERE expires > ?", (now,))}
        return scores, cooldowns

    def record(self, model: str, task: str, success: bool, latency: float, scope: str, wait: float = 0):
        with self.connect() as db:
            db.execute("""
                INSERT INTO free_performance VALUES(?,?,?,?)
                ON CONFLICT(model, task) DO UPDATE SET
                    success = 0.75 * success + 0.25 * excluded.success,
                    latency = 0.75 * latency + 0.25 * excluded.latency
            """, (model, task, int(success), latency))
            if wait:
                db.execute("DELETE FROM free_cooldown WHERE expires <= ?", (time.time(),))
                db.execute("""
                    INSERT INTO free_cooldown VALUES(?,?)
                    ON CONFLICT(scope) DO UPDATE SET expires = MAX(expires, excluded.expires)
                """, (scope, time.time() + wait))

    def rate(self, message_id: str, model: str, task: str, rating: int):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO free_feedback VALUES(?,?,?,?)", (message_id, model, task, rating))

    def ratings(self, ids: list[str]) -> dict[str, int]:
        if not ids:
            return {}
        with self.connect() as db:
            return dict(db.execute(
                "SELECT message_id, rating FROM free_feedback WHERE message_id IN (" + ",".join("?" for _ in ids) + ")",
                ids,
            ))
