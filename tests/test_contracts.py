"""检查 main 联调、引擎各阶段、HTTP 成功与失败响应的约定。"""
from __future__ import annotations

import io
import json
import subprocess
import tempfile
import unittest
import wave
from contextlib import redirect_stdout
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.config import Settings
from backend.main import create_app
from backend.models import Task
from backend.store import Store
from main import main
from music_engine.generation import extend
from music_engine.preprocessing import AudioInputError, decode
from music_engine.synthesis import Note, synthesize
from music_engine.transcription import transcribe


class ContractTests(unittest.TestCase):
    def test_entry_checks_all_routes_and_writes_wav(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "check.wav"
            summary = io.StringIO()
            with redirect_stdout(summary):
                self.assertEqual(main(["check", "--output", str(output)]), 0)
            self.assertEqual(json.loads(summary.getvalue()), {
                "status": "succeeded", "style": "baseline", "sample_rate": 16000,
                "frames": 480000, "output": str(output), "endpoints": 9,
            })
            with wave.open(str(output)) as wav:
                self.assertEqual(wav.getnframes(), 480000)

    def test_audio_contracts(self):
        original = [Note(60, 1), Note(None, 1), Note(69, 3)]
        samples, rate = decode(synthesize(original))
        self.assertEqual((len(samples), rate), (80000, 16000))
        theme = transcribe(samples, rate)
        self.assertEqual([note.pitch for note in theme], [60, None, 69])
        extended = extend(theme, "baseline", 30)
        self.assertEqual(extended[:3], theme)
        self.assertAlmostEqual(sum(note.seconds for note in extended), 30)
        self.assertNotEqual(extended[3:6], theme)

    def test_mp3_and_duration_boundaries(self):
        clip = synthesize([Note(69, 15)])
        mp3 = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "mp3", "pipe:1"], input=clip
        )
        samples, rate = decode(mp3)
        self.assertEqual(len(samples), 15 * rate)
        for seconds in (4, 16):
            with self.assertRaises(AudioInputError):
                decode(synthesize([Note(None, seconds)]))

    def test_m4a_input_is_accepted(self):
        # 手机录音常见的 M4A（AAC）应能解码
        clip = synthesize([Note(69, 6)])
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / "clip.wav"
            dst = Path(directory) / "clip.m4a"
            src.write_bytes(clip)
            subprocess.run(
                ["ffmpeg", "-v", "error", "-i", str(src), "-c:a", "aac", "-f", "mp4", str(dst)],
                check=True,
            )
            samples, rate = decode(dst.read_bytes())
        self.assertEqual(rate, 16000)
        self.assertAlmostEqual(len(samples), 6 * rate, delta=rate // 2)

    def test_silence_upload_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(auth_mode="local", data_dir=Path(directory))
            store = Store(settings.db_path, settings.data_dir)
            app = create_app(store, settings)
            with TestClient(app) as client:
                login = client.post("/api/login", json={"code": "test"})
                headers = {"Authorization": "Bearer " + login.json()["token"]}
                wav = synthesize([Note(None, 5)])
                response = client.post("/api/audio/upload", files={"file": ("quiet.wav", wav)}, headers=headers)
                self.assertEqual(response.status_code, 400)
            store.close()

    def test_response_constraints(self):
        task = {
            "id": "877d1e92-5ed8-43ca-a20f-4d19719cc431", "status": "queued",
            "style": "baseline", "created_at": 1, "expires_at": 2,
            "result_url": None, "error": None,
        }
        for bad_status in ("succeeded", "failed"):
            with self.assertRaises(ValidationError):
                Task.model_validate({**task, "status": bad_status})
        with self.assertRaises(ValueError):
            Note(128, 1.0)
        with self.assertRaises(ValueError):
            Note(60, 0.0)
