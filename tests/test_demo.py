"""后端接口与用户隔离测试。"""
from __future__ import annotations

import io
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.auth import AuthError
from backend.config import Settings
from backend.main import create_app
from backend.store import Store
from music_engine.synthesis import Note, synthesize


class BackendTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = Settings(auth_mode="local", data_dir=Path(self.tmp.name))
        self.store = Store(self.settings.db_path, self.settings.data_dir)
        self.app = create_app(self.store, self.settings)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.headers = self.login("alice")

    def tearDown(self):
        if self.client:
            self.client.__exit__(None, None, None)
        if self.store:
            self.store.close()
        self.tmp.cleanup()

    def login(self, code: str):
        response = self.client.post("/api/login", json={"code": code})
        self.assertEqual(response.status_code, 200)
        return {"Authorization": "Bearer " + response.json()["token"]}

    def upload(self, headers=None, audio=None, name="test.wav"):
        audio = audio if audio is not None else synthesize([Note(60, 6)])
        h = self.headers if headers is None else headers
        response = self.client.post("/api/audio/upload", files={"file": (name, audio)}, headers=h)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_local_login_and_default_user(self):
        upload = self.upload(headers={})
        self.assertTrue(upload["audio_id"])
        response = self.client.post("/api/music/generate", json={"audio_id": upload["audio_id"], "style": "demo"})
        self.assertEqual(response.status_code, 202)
        self.assertTrue(response.json()["id"])

    def test_user_isolation(self):
        audio = self.upload(self.headers)
        task = self.client.post("/api/music/generate", json={"audio_id": audio["audio_id"], "style": "demo"}, headers=self.headers).json()
        bob = self.login("bob")
        self.assertEqual(self.client.get("/api/music/list", headers=bob).json(), [])
        for path in [f"/api/tasks/{task['id']}", f"/api/music/{task['id']}", f"/api/music/{task['id']}/download"]:
            self.assertEqual(self.client.get(path, headers=bob).status_code, 404, path)
        self.assertEqual(self.client.delete(f"/api/music/{task['id']}", headers=bob).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/music/{task['id']}", headers=self.headers).status_code, 204)

    def test_persistence_and_download(self):
        audio = self.upload(self.headers)
        task = self.client.post("/api/music/generate", json={"audio_id": audio["audio_id"], "style": "demo"}, headers=self.headers).json()
        self.client.__exit__(None, None, None)
        self.client = None
        self.store.close()
        self.store = None
        store = Store(self.settings.db_path, self.settings.data_dir)
        app = create_app(store, self.settings)
        with TestClient(app) as client:
            login = client.post("/api/login", json={"code": "alice"})
            headers = {"Authorization": "Bearer " + login.json()["token"]}
            listing = client.get("/api/music/list", headers=headers).json()
            self.assertTrue(any(x["id"] == task["id"] for x in listing))
            response = client.get(f"/api/music/{task['id']}/download", headers=headers)
            self.assertEqual(response.status_code, 200)
            with wave.open(io.BytesIO(response.content)) as wav:
                self.assertEqual(wav.getnframes(), 480000)
        store.close()

    def test_upload_validation(self):
        silence = synthesize([Note(None, 5)])
        self.assertEqual(self.client.post("/api/audio/upload", files={"file": ("q.wav", silence)}, headers=self.headers).status_code, 400)
        self.assertEqual(self.client.post("/api/audio/upload", files={"file": ("a.txt", silence)}, headers=self.headers).status_code, 415)
        self.assertEqual(self.client.post("/api/audio/upload", files={"file": ("q.wav", b"")}, headers=self.headers).status_code, 400)

    def test_wechat_mode_requires_token_and_uses_exchange(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        settings = Settings(auth_mode="wechat", data_dir=Path(tmp.name), wechat_appid="id", wechat_secret="secret")
        async def fake_exchange(code, settings):
            if code == "bad":
                raise AuthError("微信登录失败")
            return "openid:" + code
        store = Store(settings.db_path, settings.data_dir)
        app = create_app(store, settings, exchange_code=fake_exchange)
        with TestClient(app) as client:
            self.assertEqual(client.post("/api/audio/upload", files={"file": ("a.wav", synthesize([Note(60, 5)]))}).status_code, 401)
            bad = client.post("/api/login", json={"code": "bad"})
            self.assertEqual(bad.status_code, 401)
            login = client.post("/api/login", json={"code": "ok"})
            self.assertEqual(login.status_code, 200)
            headers = {"Authorization": "Bearer " + login.json()["token"]}
            self.assertEqual(client.get("/api/music/list", headers=headers).status_code, 200)
        store.close()

    def test_demo_without_audio_and_new_styles(self):
        """demo 可不依赖录音；真实续写需要录音并接受三种风格。"""
        demo = self.client.post("/api/music/generate", json={"style": "demo"}, headers=self.headers)
        self.assertEqual(demo.status_code, 202, demo.text)
        self.assertEqual(demo.json()["style"], "demo")
        audio = self.upload(self.headers)
        with patch("backend.tasks.generate", return_value=b"wav"):
            for style in ("baseline", "calm", "bright"):
                response = self.client.post(
                    "/api/music/generate",
                    json={"audio_id": audio["audio_id"], "style": style},
                    headers=self.headers,
                )
                self.assertEqual(response.status_code, 202, response.text)
                self.assertEqual(response.json()["style"], style)
        for style in ("baseline", "calm", "bright"):
            response = self.client.post("/api/music/generate", json={"style": style}, headers=self.headers)
            self.assertEqual(response.status_code, 422, style)

    def test_m4a_upload_is_accepted(self):
        clip = synthesize([Note(69, 6)])
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / "clip.wav"
            dst = Path(directory) / "clip.m4a"
            src.write_bytes(clip)
            subprocess.run(
                ["ffmpeg", "-v", "error", "-i", str(src), "-c:a", "aac", "-f", "mp4", str(dst)],
                check=True,
            )
            upload = self.upload(self.headers, audio=dst.read_bytes(), name="clip.m4a")
        self.assertTrue(upload["audio_id"])


if __name__ == "__main__":
    unittest.main()
