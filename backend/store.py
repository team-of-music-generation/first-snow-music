from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, List, Optional
from uuid import UUID, uuid4

from .models import Style, Task


class QuotaError(RuntimeError):
    pass


@dataclass
class Upload:
    id: UUID
    user_id: str
    path: Path
    content_type: str
    size: int
    created_at: int
    expires_at: int


class Store:
    """SQLite + 本地文件存储；所有方法串行化写操作。"""

    def __init__(
        self,
        db_path: str | Path,
        data_dir: str | Path,
        ttl_seconds: int = 24 * 60 * 60,
        session_ttl_seconds: int = 7 * 24 * 60 * 60,
        max_uploads: int = 20,
        max_tasks: int = 50,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.uploads_dir = self.data_dir / "uploads"
        self.results_dir = self.data_dir / "results"
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.results_dir.mkdir(parents=True, exist_ok=True)
        self.ttl_seconds = int(ttl_seconds)
        self.session_ttl_seconds = int(session_ttl_seconds)
        self.max_uploads = int(max_uploads)
        self.max_tasks = int(max_tasks)
        self.clock = clock
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA busy_timeout = 5000")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    openid TEXT UNIQUE NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    expires_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS uploads (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    path TEXT NOT NULL,
                    content_type TEXT,
                    size INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    audio_id TEXT,
                    style TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error TEXT,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    result_path TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_tasks_user_created ON tasks(user_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_tasks_expires ON tasks(expires_at);
                CREATE INDEX IF NOT EXISTS idx_uploads_user ON uploads(user_id);
                CREATE INDEX IF NOT EXISTS idx_uploads_expires ON uploads(expires_at);
                CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);
                """
            )
            self._migrate_task_audio_nullable()

    def _migrate_task_audio_nullable(self) -> None:
        """旧库的 audio_id 为 NOT NULL；demo 可无录音，顺手做无损迁移。"""
        columns = {row["name"]: row for row in self._conn.execute("PRAGMA table_info(tasks)")}
        if not columns or int(columns["audio_id"]["notnull"]) == 0:
            return
        self._conn.executescript(
            """
            BEGIN IMMEDIATE;
            DROP TABLE IF EXISTS tasks_new;
            CREATE TABLE tasks_new (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                audio_id TEXT,
                style TEXT NOT NULL,
                status TEXT NOT NULL,
                error TEXT,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                result_path TEXT,
                attempts INTEGER NOT NULL DEFAULT 0
            );
            INSERT INTO tasks_new(id, user_id, audio_id, style, status, error, created_at, expires_at, result_path, attempts)
            SELECT id, user_id, audio_id, style, status, error, created_at, expires_at, result_path, attempts FROM tasks;
            DROP TABLE tasks;
            ALTER TABLE tasks_new RENAME TO tasks;
            CREATE INDEX IF NOT EXISTS idx_tasks_user_created ON tasks(user_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_tasks_expires ON tasks(expires_at);
            COMMIT;
            """
        )

    def _now(self) -> int:
        return int(self.clock())

    def _hash(self, token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def _delete_file(self, path: str | Path | None) -> None:
        if not path:
            return
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass

    def get_or_create_user(self, openid: str) -> str:
        with self._lock:
            row = self._conn.execute("SELECT id FROM users WHERE openid = ?", (openid,)).fetchone()
            if row:
                return str(row["id"])
            user_id = str(uuid4())
            self._conn.execute(
                "INSERT INTO users(id, openid, created_at) VALUES (?, ?, ?)",
                (user_id, openid, self._now()),
            )
            return user_id

    def create_session(self, user_id: str) -> tuple[str, int]:
        token = secrets.token_urlsafe(32)
        expires_at = self._now() + self.session_ttl_seconds
        with self._lock:
            self._conn.execute(
                "INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                (self._hash(token), user_id, expires_at),
            )
        return token, expires_at

    def verify_token(self, token: str) -> Optional[str]:
        if not token:
            return None
        now = self._now()
        with self._lock:
            row = self._conn.execute(
                "SELECT user_id, expires_at FROM sessions WHERE token_hash = ?",
                (self._hash(token),),
            ).fetchone()
            if not row:
                return None
            if int(row["expires_at"]) <= now:
                self._conn.execute("DELETE FROM sessions WHERE token_hash = ?", (self._hash(token),))
                return None
            return str(row["user_id"])

    def count_uploads(self, user_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM uploads WHERE user_id = ? AND expires_at > ?",
                (user_id, self._now()),
            ).fetchone()
            return int(row["n"])

    def count_tasks(self, user_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM tasks WHERE user_id = ? AND expires_at > ?",
                (user_id, self._now()),
            ).fetchone()
            return int(row["n"])

    def create_upload(self, user_id: str, content: bytes, suffix: str, content_type: str = "") -> Upload:
        now = self._now()
        with self._lock:
            if self.count_uploads(user_id) >= self.max_uploads:
                raise QuotaError("录音已达 20 条，请等待过期")
            upload_id = uuid4()
            path = self.uploads_dir / (str(upload_id) + suffix)
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_bytes(content)
            os.replace(tmp, path)
            try:
                self._conn.execute(
                    "INSERT INTO uploads(id, user_id, path, content_type, size, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (str(upload_id), user_id, str(path), content_type, len(content), now, now + self.ttl_seconds),
                )
            except Exception:
                self._delete_file(path)
                raise
            return Upload(upload_id, user_id, path, content_type, len(content), now, now + self.ttl_seconds)

    def get_upload(self, user_id: str, audio_id: str | UUID) -> Optional[Upload]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM uploads WHERE id = ? AND user_id = ?", (str(audio_id), user_id)
            ).fetchone()
            if not row or int(row["expires_at"]) <= self._now():
                return None
            return Upload(
                UUID(row["id"]), str(row["user_id"]), Path(row["path"]), row["content_type"] or "",
                int(row["size"]), int(row["created_at"]), int(row["expires_at"]),
            )

    def add_task(self, user_id: str, audio_id: str | UUID | None, style: Style) -> Task:
        now = self._now()
        with self._lock:
            if self.count_tasks(user_id) >= self.max_tasks:
                raise QuotaError("作品已达 50 个，请先删除部分作品")
            if audio_id is None:
                if style != "demo":
                    raise FileNotFoundError("录音已过期，请重新上传")
                stored_audio_id = None
            else:
                if not self._conn.execute(
                    "SELECT 1 FROM uploads WHERE id = ? AND user_id = ? AND expires_at > ?",
                    (str(audio_id), user_id, now),
                ).fetchone():
                    raise FileNotFoundError("录音已过期，请重新上传")
                stored_audio_id = str(audio_id)
            task_id = uuid4()
            self._conn.execute(
                "INSERT INTO tasks(id, user_id, audio_id, style, status, created_at, expires_at, attempts) VALUES (?, ?, ?, ?, 'queued', ?, ?, 0)",
                (str(task_id), user_id, stored_audio_id, style, now, now + self.ttl_seconds),
            )
            return Task(id=task_id, status="queued", style=style, created_at=now, expires_at=now + self.ttl_seconds)

    def _task_row(self, row: sqlite3.Row) -> Task:
        tid = UUID(row["id"])
        succeeded = row["status"] == "succeeded" and row["result_path"] is not None
        return Task(
            id=tid,
            status=row["status"],
            style=row["style"],
            created_at=int(row["created_at"]),
            expires_at=int(row["expires_at"]),
            result_url=("/api/music/{}/download".format(tid) if succeeded else None),
            error=row["error"],
        )

    def get_task(self, user_id: str, task_id: str | UUID) -> Optional[Task]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tasks WHERE id = ? AND user_id = ?", (str(task_id), user_id)
            ).fetchone()
            if not row or int(row["expires_at"]) <= self._now():
                return None
            return self._task_row(row)

    def list_tasks(self, user_id: str) -> List[Task]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM tasks WHERE user_id = ? AND expires_at > ? ORDER BY created_at DESC, rowid DESC",
                (user_id, self._now()),
            ).fetchall()
            return [self._task_row(r) for r in rows]

    def mark_running(self, task_id: str | UUID, user_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE tasks SET status = 'running', attempts = attempts + 1 WHERE id = ? AND user_id = ? AND status = 'queued'",
                (str(task_id), user_id),
            )
            return cur.rowcount == 1

    def bump_attempt(self, task_id: str | UUID, user_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE tasks SET attempts = attempts + 1 WHERE id = ? AND user_id = ? AND status = 'running'",
                (str(task_id), user_id),
            )

    def complete_task(self, task_id: str | UUID, user_id: str, wav: bytes) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT status, result_path FROM tasks WHERE id = ? AND user_id = ?", (str(task_id), user_id)
            ).fetchone()
            if not row or row["status"] != "running":
                return False
            path = self.results_dir / (str(task_id) + ".wav")
            tmp = path.with_suffix(".wav.tmp")
            tmp.write_bytes(wav)
            os.replace(tmp, path)
            cur = self._conn.execute(
                "UPDATE tasks SET status = 'succeeded', result_path = ?, error = NULL WHERE id = ? AND user_id = ? AND status = 'running'",
                (str(path), str(task_id), user_id),
            )
            if cur.rowcount != 1:
                self._delete_file(path)
                return False
            return True

    def fail_task(self, task_id: str | UUID, user_id: str, error: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE tasks SET status = 'failed', error = ?, result_path = NULL WHERE id = ? AND user_id = ? AND status IN ('queued', 'running')",
                (error[:500], str(task_id), user_id),
            )
            return cur.rowcount == 1

    def delete_task(self, user_id: str, task_id: str | UUID) -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT user_id, result_path FROM tasks WHERE id = ?", (str(task_id),)
            ).fetchone()
            if not row:
                return "missing"
            if str(row["user_id"]) != user_id:
                return "forbidden"
            self._delete_file(row["result_path"])
            self._conn.execute("DELETE FROM tasks WHERE id = ? AND user_id = ?", (str(task_id), user_id))
            return "deleted"

    def result_path(self, user_id: str, task_id: str | UUID) -> Optional[Path]:
        with self._lock:
            row = self._conn.execute(
                "SELECT result_path FROM tasks WHERE id = ? AND user_id = ? AND status = 'succeeded'",
                (str(task_id), user_id),
            ).fetchone()
            if not row or not row["result_path"]:
                return None
            return Path(row["result_path"])

    def recover_interrupted(self) -> int:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE tasks SET status = 'failed', error = ?, result_path = NULL WHERE status IN ('queued', 'running')",
                ("服务重启，请重新生成",),
            )
            return cur.rowcount

    def purge(self, now: Optional[int] = None) -> None:
        now = self._now() if now is None else int(now)
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, result_path FROM tasks WHERE expires_at <= ?", (now,)
            ).fetchall()
            for row in rows:
                self._delete_file(row["result_path"])
                self._conn.execute("DELETE FROM tasks WHERE id = ?", (row["id"],))
            rows = self._conn.execute("SELECT path FROM uploads WHERE expires_at <= ?", (now,)).fetchall()
            for row in rows:
                self._delete_file(row["path"])
                self._conn.execute("DELETE FROM uploads WHERE path = ?", (row["path"],))
            self._conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))

    def close(self) -> None:
        with self._lock:
            self._conn.close()
