# -*- coding: utf-8 -*-
"""音准校正测试。"""
import unittest

from music_engine.pitch_correction import pitch_correct
from music_engine.synthesis import Note


def theme_of(pitches, seconds=0.5):
    return [Note(p, seconds) for p in pitches]


class PitchCorrectionTest(unittest.TestCase):
    def test_in_tune_input_unchanged(self):
        # 已在 C 大调内，校正不应改动
        theme = theme_of([60, 62, 64, 65, 67, 69, 71, 72])
        self.assertEqual(pitch_correct(theme), theme)

    def test_flat_input_corrected(self):
        # 模拟整体偏低约半音的小星星（转写到低半音）
        flat = theme_of([47, 47, 54, 54, 56, 56, 54, 52, 52, 51, 51, 48, 49, 46])
        corr = pitch_correct(flat)
        self.assertEqual([n.pitch for n in corr], [48, 48, 55, 55, 57, 57, 55, 53, 53, 52, 52, 48, 50, 47])

    def test_minor_scale_unchanged(self):
        # A 小调音阶：已在小调内，不应被强行改成大调
        theme = theme_of([69, 71, 72, 74, 76, 77, 79])
        self.assertEqual(pitch_correct(theme), theme)

    def test_rests_preserved(self):
        theme = [Note(60, 1), Note(None, 1), Note(69, 3)]
        self.assertEqual(pitch_correct(theme), theme)

    def test_too_few_notes_unchanged(self):
        theme = theme_of([60, 62])
        self.assertEqual(pitch_correct(theme), theme)


if __name__ == "__main__":
    unittest.main()
