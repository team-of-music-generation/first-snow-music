# -*- coding: utf-8 -*-
"""MIDI-GPT 续写的辅助函数测试（模式检测、音域约束）。不跑模型推理。"""
import unittest

from music_engine.synthesis import Note

try:
    from music_engine.generation_midigpt import _constrain_register, _detect_mode
    HAS_MIDIGPT = True
except ImportError:
    HAS_MIDIGPT = False


def theme_of(pitches, seconds=0.4):
    return [Note(p, seconds) for p in pitches]


@unittest.skipUnless(HAS_MIDIGPT, "需要 midigpt + 模型文件")
class ModeDetectionTest(unittest.TestCase):
    def test_c_major(self):
        t = theme_of([60, 62, 64, 65, 67, 69, 71, 72, 72, 71, 69, 67, 65, 64, 62, 60])
        self.assertEqual(_detect_mode(t), "major")

    def test_a_natural_minor(self):
        # A 自然小调与 C 大调音级集合相同，只有靠主音才能区分
        t = theme_of([69, 71, 72, 74, 76, 77, 79, 77, 76, 74, 72, 71, 69])
        self.assertEqual(_detect_mode(t), "minor")

    def test_a_minor_triad(self):
        t = theme_of([69, 72, 76, 69])
        self.assertEqual(_detect_mode(t), "minor")

    def test_twinkle_is_major(self):
        t = theme_of([60, 60, 67, 67, 69, 69, 67, 65, 65, 64, 64, 62, 62, 60])
        self.assertEqual(_detect_mode(t), "major")


@unittest.skipUnless(HAS_MIDIGPT, "需要 midigpt + 模型文件")
class RegisterConstraintTest(unittest.TestCase):
    def test_octave_too_high_is_brought_down(self):
        theme = theme_of([55, 57, 60, 55])
        cont = [Note(67, 0.5), Note(69, 0.5), Note(72, 0.5), Note(67, 0.5)]
        fixed = _constrain_register(theme, cont)
        self.assertEqual([n.pitch for n in fixed], [55, 57, 60, 55])

    def test_in_range_unchanged(self):
        theme = theme_of([55, 57, 60, 55])
        cont = [Note(57, 0.5), Note(60, 0.5)]
        self.assertEqual(_constrain_register(theme, cont), cont)


if __name__ == "__main__":
    unittest.main()
