"""本地接口冒烟测试，防止演示接口意外接收未实现的风格。"""
import io
import unittest
import wave
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.services import DemoStore
from music_engine.synthesis import Note, synthesize


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.store = DemoStore()
        self.enterContext(patch("backend.main.store", self.store))
        self.client = self.enterContext(TestClient(app))

    def test_round_trip(self):
        sample = synthesize([Note(60, 5)])
        response = self.client.post("/api/audio/upload", files={"file": ("test.wav", sample)})
        self.assertEqual(response.status_code, 201)
        body = {"audio_id": response.json()["audio_id"]}
        response = self.client.post("/api/music/generate", json=body)
        self.assertEqual(response.status_code, 202)
        task_id = response.json()["id"]
        task = self.client.get(f"/api/tasks/{task_id}").json()
        self.assertEqual(task["status"], "succeeded")
        self.assertEqual(self.client.get("/api/music/list").json(), [task])
        with wave.open(io.BytesIO(self.client.get(task["result_url"]).content)) as wav:
            self.assertEqual(wav.getnchannels(), 1)
            self.assertEqual(wav.getnframes(), wav.getframerate() * 30)
        self.assertEqual(self.client.delete(f"/api/music/{task_id}").status_code, 204)
        self.assertEqual(self.client.get(task["result_url"]).status_code, 404)
        self.assertEqual(self.client.post("/api/music/generate", json={**body, "style": "pop"}).status_code, 422)

    def test_invalid_upload_and_expiry(self):
        response = self.client.post("/api/audio/upload", files={"file": ("empty.wav", b"")})
        self.assertEqual(response.status_code, 400)
        task = self.store.add_task("demo")
        task.expires_at = 0
        self.store.results[task.id] = b"expired"
        self.assertEqual(self.client.get(f"/api/tasks/{task.id}").status_code, 404)
        self.assertFalse(self.store.results)
