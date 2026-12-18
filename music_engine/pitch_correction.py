# -*- coding: utf-8 -*-
"""音准校正（自动修音）。

把哼唱转写出的音符整体校正到最近的自然调（大调/小调），缓解"整体偏低/偏高
半音"这类系统性音准问题。仅当校正能显著提高"落在调内"的比例时才生效，
对本来就在调上的输入不产生改动。

安全约束（避免修过头）：
- 有音高的音少于 MIN_VOICED 个时不修（样本太少无法判断调）；
- 整体平移幅度超过 MAX_SHIFT 个半音时不修（正常人声不会偏这么多）。

可用环境变量 SNOW_PITCH_CORRECT=0 关闭。
"""
import os

from .synthesis import Note

MAJOR = {0, 2, 4, 5, 7, 9, 11}
MINOR = {0, 2, 3, 5, 7, 8, 10}

# 校正带来的"调内比例"提升至少要达到这个值，避免把本来准的音改坏。
MIN_GAIN = 0.15
# 至少需要的有音高音数，才尝试修音。
MIN_VOICED = 5
# 允许的最大整体平移（半音数）。
MAX_SHIFT = 3


def _snap(pitch, scale):
    """把音高吸附到最近的调内音，保持八度。"""
    candidates = []
    for octave in range(-1, 2):
        for degree in scale:
            cand = (pitch - pitch % 12) + degree + 12 * octave
            if 0 <= cand <= 127:
                candidates.append(cand)
    if not candidates:
        return max(0, min(127, pitch))
    return min(candidates, key=lambda c: abs(c - pitch))


def _fit(hist, total, shift, scale):
    """平移 shift 个半音后，落在指定音阶内的时值占比。"""
    return sum(w for pc, w in hist.items() if (pc + shift) % 12 in scale) / total


def pitch_correct(notes: list[Note]) -> list[Note]:
    """整体校正音准，返回新列表，不修改输入。无足够音高时原样返回。"""
    if os.environ.get("SNOW_PITCH_CORRECT") == "0":
        return notes

    voiced = [(n.pitch, n.seconds) for n in notes if n.pitch is not None]
    if len(voiced) < MIN_VOICED:
        return notes

    hist: dict[int, float] = {}
    for pitch, dur in voiced:
        hist[pitch % 12] = hist.get(pitch % 12, 0.0) + dur
    total = sum(hist.values())
    if total <= 0:
        return notes

    # 找使"落在调内"比例最大的整体平移
    best_shift, best_ratio = 0, 0.0
    for shift in range(12):
        ratio = max(_fit(hist, total, shift, MAJOR), _fit(hist, total, shift, MINOR))
        if ratio > best_ratio:
            best_shift, best_ratio = shift, ratio

    # 平移幅度过大，说明不是系统性偏低/偏高，而是哼唱不稳定，放弃校正
    if best_shift > MAX_SHIFT and best_shift < 12 - MAX_SHIFT:
        return notes

    base_ratio = max(_fit(hist, total, 0, MAJOR), _fit(hist, total, 0, MINOR))
    if best_shift == 0 or best_ratio - base_ratio < MIN_GAIN:
        return notes

    # 判断大调还是小调
    scale = MAJOR if _fit(hist, total, best_shift, MAJOR) >= _fit(hist, total, best_shift, MINOR) else MINOR

    out = []
    for n in notes:
        if n.pitch is None:
            out.append(n)
        else:
            out.append(Note(_snap(n.pitch + best_shift, scale), n.seconds))
    return out
