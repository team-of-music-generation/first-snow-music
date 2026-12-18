# -*- coding: utf-8 -*-
"""transcpybe 转写回归测试。

用合成音（有标准答案）验证：音高识别、连续同音切分、完整链路。
需要 transcpybe + torchcrepe + ffmpeg；未安装时自动跳过。
"""
import unittest

from music_engine.pipeline import generate
from music_engine.synthesis import Note, synthesize

try:
    from music_engine.preprocessing import decode
    from music_engine.transcription_transcpybe import transcribe as transcpybe_transcribe
    HAS_TRANSCPYBE = True
except ImportError:
    HAS_TRANSCPYBE = False


def synth_wav(pitches, seconds=0.5):
    """用项目自带的 synthesize 生成一段已知音高的 WAV。"""
    return synthesize([Note(p, seconds) for p in pitches])


@unittest.skipUnless(HAS_TRANSCPYBE, "需要 transcpybe + torchcrepe + ffmpeg")
class TranscriptionTranscpybeTest(unittest.TestCase):
    def _pitches(self, wav):
        samples, rate = decode(wav)
        return [n.pitch for n in transcpybe_transcribe(samples, rate) if n.pitch is not None]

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

    def test_duration_contract(self):
        """转写结果覆盖输入全长（含首尾与音符间休止）。"""
        wav = synthesize([Note(60, 1), Note(None, 1), Note(69, 3)])
        samples, rate = decode(wav)
        theme = transcpybe_transcribe(samples, rate)
        self.assertAlmostEqual(sum(n.seconds for n in theme), len(samples) / rate, places=3)

    def test_full_pipeline_exact_length(self):
        melody = [60, 62, 64, 65, 67, 69, 71, 72, 71, 69, 67, 65, 64, 62, 60]
        wav = generate(synth_wav(melody), "baseline")
        self.assertEqual(len(wav), 960044)
        self.assertTrue(wav.startswith(b"RIFF"))


if __name__ == "__main__":
    unittest.main()
