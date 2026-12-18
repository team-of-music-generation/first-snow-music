"""任务状态机、重试、超时和重启中断测试。"""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.config import Settings
from backend.store import Store
from backend.tasks import render_task


class TaskTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.settings = Settings(auth_mode="local", data_dir=self.dir, task_timeout_seconds=0.2, task_max_retries=1)
        self.store = Store(self.settings.db_path, self.settings.data_dir)
        self.user = self.store.get_or_create_user("local:test")
        self.upload = self.store.create_upload(self.user, b"x", ".wav")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def make_task(self):
        return self.store.add_task(self.user, self.upload.id, "demo")

    async def test_retry_then_success(self):
        task = self.make_task()
        with patch("backend.tasks.generate", side_effect=[RuntimeError("x"), b"wav"]):
            await render_task(self.store, task.id, self.user, task.style, b"x", self.settings)
        self.assertEqual(self.store.get_task(self.user, task.id).status, "succeeded")

    async def test_retry_then_fail(self):
        task = self.make_task()
        with patch("backend.tasks.generate", side_effect=[RuntimeError("x"), RuntimeError("y")]):
            await render_task(self.store, task.id, self.user, task.style, b"x", self.settings)
        failed = self.store.get_task(self.user, task.id)
        self.assertEqual(failed.status, "failed")
        self.assertEqual(failed.error, "生成失败，请重新提交")

    async def test_timeout_fails(self):
        task = self.make_task()
        def slow(audio, style):
            time.sleep(0.6)
            return b"wav"
        with patch("backend.tasks.generate", side_effect=slow):
            await render_task(self.store, task.id, self.user, task.style, b"x", self.settings)
        failed = self.store.get_task(self.user, task.id)
        self.assertEqual(failed.status, "failed")
        self.assertIn("超时", failed.error)

    async def test_restart_marks_interrupted_failed(self):
        task = self.make_task()
        self.store.recover_interrupted()
        failed = self.store.get_task(self.user, task.id)
        self.assertEqual(failed.status, "failed")
        self.assertIn("服务重启", failed.error)


if __name__ == "__main__":
    unittest.main()
