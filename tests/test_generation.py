# -*- coding: utf-8 -*-
"""阶段 3 浅规则续写测试。

不依赖 torch / ffmpeg，只测 extend 的乐理约束、风格区分与边界。
"""
import unittest

from music_engine.generation import extend
from music_engine.synthesis import Note


def theme_of(pitches, seconds=0.5):
    """用等长音符构造一条简单主题。"""
    return [Note(p, seconds) for p in pitches]


def voiced_pitches(notes):
    """只看有音高的音，忽略休止。"""
    return [n.pitch for n in notes if n.pitch is not None]


class ExtendContractTest(unittest.TestCase):
    """和接口契约相关：主题保留、总时长、有发展、不改输入。"""

    def test_theme_preserved_and_total_duration(self):
        theme = [Note(60, 1), Note(None, 1), Note(69, 3)]
        out = extend(theme, "baseline", 30)
        self.assertEqual(out[:3], theme)
        self.assertAlmostEqual(sum(n.seconds for n in out), 30, places=6)

    def test_continuation_develops(self):
        theme = theme_of([60, 62, 64, 65])
        out = extend(theme, "baseline", 30)
        cont = out[len(theme):]
        self.assertTrue(cont)
        self.assertNotEqual(voiced_pitches(cont), voiced_pitches(theme))

    def test_does_not_mutate_input(self):
        theme = theme_of([60, 62, 64])
        snapshot = list(theme)
        extend(theme, "baseline", 30)
        self.assertEqual(theme, snapshot)

    def test_exact_fit_returns_theme(self):
        theme = [Note(60, 2), Note(62, 2)]
        self.assertEqual(extend(theme, "baseline", 4), theme)


class ExtendMusicalTest(unittest.TestCase):
    """乐理约束：音阶内、收在主音、风格可区分、有呼吸停顿。"""

    def test_tonality_kept(self):
        theme = theme_of([60, 62, 64, 60, 60, 62, 64, 60])
        out = extend(theme, "baseline", 30)
        pcs = {n.pitch % 12 for n in theme}
        for p in voiced_pitches(out[len(theme):]):
            self.assertIn(p % 12, pcs)

    def test_ends_on_tonic(self):
        theme = theme_of([60, 62, 64, 65, 67])
        out = extend(theme, "baseline", 30)
        self.assertEqual(out[-1].pitch, 67)

    def test_has_phrase_rests(self):
        theme = theme_of([60, 62, 64, 65, 67, 69, 71])
        out = extend(theme, "baseline", 30)
        rest = [n for n in out[len(theme):] if n.pitch is None]
        self.assertTrue(rest, "续写段落里应有乐句呼吸停顿")

    def test_styles_differ(self):
        theme = theme_of([60, 62, 64, 65, 67, 69, 71])
        calm = voiced_pitches(extend(theme, "calm", 30))
        bright = voiced_pitches(extend(theme, "bright", 30))
        self.assertNotEqual(calm, bright)

    def test_styles_keep_tonality(self):
        theme = theme_of([60, 62, 64, 65, 67, 69, 71])
        pcs = {n.pitch % 12 for n in theme}
        for style in ("baseline", "calm", "bright"):
            out = extend(theme, style, 30)
            self.assertAlmostEqual(sum(n.seconds for n in out), 30, places=6)
            for p in voiced_pitches(out[len(theme):]):
                self.assertIn(p % 12, pcs)


class ExtendErrorTest(unittest.TestCase):
    def test_errors(self):
        with self.assertRaises(ValueError):
            extend([], "baseline", 30)
        with self.assertRaises(ValueError):
            extend([Note(None, 1)], "baseline", 30)
        with self.assertRaises(ValueError):
            extend([Note(60, 1)], "nope", 30)
        with self.assertRaises(ValueError):
            extend([Note(60, 5)], "baseline", 3)


if __name__ == "__main__":
    unittest.main()
