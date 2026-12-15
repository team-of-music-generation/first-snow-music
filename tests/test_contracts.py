"""检查 main 联调、引擎各阶段、HTTP 成功与失败响应的约定。"""
import io
import json
import subprocess
import tempfile
import unittest
import wave
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.main import app
from backend.models import Task
from backend.services import DemoStore
from main import main
from music_engine.generation import extend
from music_engine.preprocessing import AudioInputError, decode
from music_engine.synthesis import Note, synthesize
from music_engine.transcription import transcribe


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.store = DemoStore()
        self.enterContext(patch("backend.main.store", self.store))

    def test_entry_checks_all_routes_and_writes_wav(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "check.wav"
            summary = io.StringIO()
            with redirect_stdout(summary):
                self.assertEqual(main(["check", "--output", str(output)]), 0)
            self.assertEqual(json.loads(summary.getvalue()), {
                "status": "succeeded", "style": "baseline", "sample_rate": 16000,
                "frames": 480000, "output": str(output), "endpoints": 8,
            })
            with wave.open(str(output)) as wav:
                self.assertEqual(wav.getnframes(), 480000)
            self.assertEqual(self.store.tasks, {})
            self.assertEqual(self.store.results, {})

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

    def test_silence_results_in_failed_task(self):
        with TestClient(app) as client:
            wav = synthesize([Note(None, 5)])
            upload = client.post("/api/audio/upload", files={"file": ("quiet.wav", wav)})
            self.assertEqual(upload.status_code, 201)
            response = client.post("/api/music/generate", json={**upload.json(), "style": "baseline"})
            self.assertEqual(response.status_code, 202)
            self.assertEqual(response.json()["status"], "queued")
            task_id = response.json()["id"]
            task = client.get(f"/api/tasks/{task_id}").json()
            self.assertEqual(task["status"], "failed")
            self.assertIn("有效声音", task["error"])
            self.assertIsNone(task["result_url"])
            self.assertEqual(client.get(f"/api/music/{task_id}/download").status_code, 409)

    def test_response_constraints(self):
        task = self.store.add_task("baseline").model_dump()
        for bad_status in ("succeeded", "failed"):
            with self.assertRaises(ValidationError):
                Task.model_validate({**task, "status": bad_status})
        with self.assertRaises(ValueError):
            Note(128, 1.0)
        with self.assertRaises(ValueError):
            Note(60, 0.0)
