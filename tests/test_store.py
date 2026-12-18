"""旧数据库兼容性测试：tasks.audio_id 从 NOT NULL 迁移为可空。"""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from backend.store import Store


class LegacyTaskSchemaTest(unittest.TestCase):
    def test_demo_task_inserted_after_legacy_schema_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "music.db"
            conn = sqlite3.connect(db_path)
            conn.executescript(
                """
                CREATE TABLE tasks (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    audio_id TEXT NOT NULL,
                    style TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error TEXT,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    result_path TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0
                );
                INSERT INTO tasks(id, user_id, audio_id, style, status, error, created_at, expires_at, result_path, attempts)
                VALUES ('00000000-0000-0000-0000-000000000001', 'legacy', 'old-audio', 'demo', 'failed', 'legacy error', 1, 9999999999, NULL, 0);
                """
            )
            conn.commit()
            conn.close()

            store = Store(db_path, directory)
            try:
                self.assertIsNotNone(store.get_task("legacy", "00000000-0000-0000-0000-000000000001"))
                user = store.get_or_create_user("local:demo")
                task = store.add_task(user, None, "demo")
                self.assertEqual(task.style, "demo")
            finally:
                store.close()

            conn = sqlite3.connect(db_path)
            try:
                columns = {row[1]: row for row in conn.execute("PRAGMA table_info(tasks)")}
                self.assertEqual(columns["audio_id"][3], 0)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()