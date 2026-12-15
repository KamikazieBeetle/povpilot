"""SQLite store. One row per captured clip; the draft lives on the same row."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

# Status flow:
#   new -> drafting -> pending -> approved -> publishing -> posted
#                   \-> skipped            \-> failed
#   pending -> rejected
STATUSES = ("new", "drafting", "pending", "skipped", "approved", "publishing", "posted", "rejected", "failed")

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    sha256        TEXT UNIQUE NOT NULL,
    src_path      TEXT NOT NULL,
    kind          TEXT NOT NULL,              -- photo | video
    duration      REAL,
    width         INTEGER,
    height        INTEGER,
    transcript    TEXT,
    status        TEXT NOT NULL DEFAULT 'new',
    draft         TEXT,                       -- JSON of brain.Draft
    revisions     INTEGER NOT NULL DEFAULT 0,
    public_name   TEXT,                       -- rendered file inside public_dir
    thumb_name    TEXT,
    results       TEXT,                       -- JSON {platform: {...}}
    error         TEXT,
    created_at    REAL NOT NULL,
    updated_at    REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS posts_status ON posts(status);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

_JSON_COLS = ("draft", "results")


class DB:
    def __init__(self, path: Path | str):
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        d = dict(row)
        for col in _JSON_COLS:
            d[col] = json.loads(d[col]) if d[col] else None
        return d

    # ---- small key/value store: connected accounts, paired phone, voice profile
    def get_kv(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set_kv(self, key: str, value: Any) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)),
            )
            self._conn.commit()

    def del_kv(self, key: str) -> Any:
        """Delete and return the old value (None if absent)."""
        with self._lock:
            old = self.get_kv(key)
            self._conn.execute("DELETE FROM kv WHERE key=?", (key,))
            self._conn.commit()
        return old

    def count(self) -> int:
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]

    def add(self, sha256: str, src_path: str, kind: str) -> tuple[dict[str, Any], bool]:
        """Insert a clip. Returns (row, created). Duplicate uploads are no-ops."""
        now = time.time()
        with self._lock:
            existing = self._conn.execute("SELECT * FROM posts WHERE sha256=?", (sha256,)).fetchone()
            if existing:
                return self._row(existing), False  # type: ignore[return-value]
            cur = self._conn.execute(
                "INSERT INTO posts (sha256, src_path, kind, created_at, updated_at) VALUES (?,?,?,?,?)",
                (sha256, src_path, kind, now, now),
            )
            self._conn.commit()
            return self.get(cur.lastrowid), True  # type: ignore[return-value,arg-type]

    def get(self, post_id: int) -> dict[str, Any] | None:
        with self._lock:
            return self._row(self._conn.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone())

    def update(self, post_id: int, **fields: Any) -> dict[str, Any]:
        if "status" in fields and fields["status"] not in STATUSES:
            raise ValueError(f"bad status {fields['status']}")
        for col in _JSON_COLS:
            if col in fields and fields[col] is not None:
                fields[col] = json.dumps(fields[col])
        fields["updated_at"] = time.time()
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._lock:
            self._conn.execute(f"UPDATE posts SET {cols} WHERE id=?", (*fields.values(), post_id))
            self._conn.commit()
        return self.get(post_id)  # type: ignore[return-value]

    def claim(self, from_status: str, to_status: str) -> dict[str, Any] | None:
        """Atomically move the oldest row in from_status to to_status and return it."""
        with self._lock:
            row = self._conn.execute(
                "SELECT id FROM posts WHERE status=? ORDER BY id LIMIT 1", (from_status,)
            ).fetchone()
            if not row:
                return None
            return self.update(row["id"], status=to_status)

    def list(self, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            if status:
                rows = self._conn.execute(
                    "SELECT * FROM posts WHERE status=? ORDER BY id DESC LIMIT ?", (status, limit)
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM posts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def recent_captions(self, limit: int = 8) -> list[str]:
        return [p["draft"]["caption"] for p in self.list("posted", limit) if p["draft"]]

    def requeue_stuck(self) -> None:
        """After a crash, put half-finished work back in the queue."""
        with self._lock:
            self._conn.execute("UPDATE posts SET status='new' WHERE status='drafting'")
            # Never auto-retry a publish: it may have gone out. Surface it instead.
            self._conn.execute(
                "UPDATE posts SET status='failed', error='Interrupted while publishing. "
                "Check the account before retrying.' WHERE status='publishing'"
            )
            self._conn.commit()
