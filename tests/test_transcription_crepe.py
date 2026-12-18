# -*- coding: utf-8 -*-
"""CREPE 转写回归测试。

用合成音（有标准答案）验证：音高识别准确率、连续同音切分、完整链路。
需要 torch + torchcrepe + ffmpeg；未安装 torchcrepe 时自动跳过。
"""
import unittest

from music_engine.pipeline import generate
from music_engine.synthesis import Note, synthesize

try:
    from music_engine.preprocessing import decode
    from music_engine.transcription_crepe import transcribe as crepe_transcribe
    HAS_CREPE = True
except ImportError:
    HAS_CREPE = False


def synth_wav(pitches, seconds=0.5):
    """用项目自带的 synthesize 生成一段已知音高的 WAV。"""
    return synthesize([Note(p, seconds) for p in pitches])


class PipelineDemoTest(unittest.TestCase):
    """不依赖 torch/ffmpeg 的基础测试。"""

    def test_demo_output(self):
        wav = generate(b"", "demo")
        self.assertEqual(len(wav), 960044)
        self.assertTrue(wav.startswith(b"RIFF"))


@unittest.skipUnless(HAS_CREPE, "需要 torch + torchcrepe + ffmpeg")
class TranscriptionCrepeTest(unittest.TestCase):
    def _pitches(self, wav):
        samples, rate = decode(wav)
        return [n.pitch for n in crepe_transcribe(samples, rate) if n.pitch is not None]

    def test_scale(self):
        std = [60, 62, 64, 65, 67, 69, 71, 72, 71, 69, 67, 65, 64, 62, 60]
        self.assertEqual(self._pitches(synth_wav(std)), std)

    def test_twinkle_repeated_notes(self):
        std = [60, 60, 67, 67, 69, 69, 67, 65, 65, 64, 64, 62, 62, 60]
        self.assertEqual(self._pitches(synth_wav(std)), std)

    def test_two_tigers(self):
        std = [60, 62, 64, 60, 60, 62, 64, 60, 64, 65, 67, 64, 65, 67,
               67, 69, 67, 65, 64, 60, 67, 69, 67, 65, 64, 60, 60, 67,
               60, 60, 67, 60]
        self.assertEqual(self._pitches(synth_wav(std, seconds=0.4)), std)

    def test_baseline_full_pipeline(self):
        melody = [60, 62, 64, 65, 67, 69, 71, 72, 71, 69, 67, 65, 64, 62, 60]
        wav = generate(synth_wav(melody), "baseline")
        self.assertEqual(len(wav), 960044)
        self.assertTrue(wav.startswith(b"RIFF"))


if __name__ == "__main__":
    unittest.main()
