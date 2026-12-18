# -*- coding: utf-8 -*-
"""CREPE 音高转写（阶段 2 新版，含音符起点检测）。

流程：
1. torchcrepe 逐帧估计音高 + 置信度
2. 能量法检测音符起点（onset）
3. 按 onset 分段，每段取中位数音高 -> Note（消除轻微抖动）
"""
import math

from .preprocessing import AudioInputError
from .synthesis import Note

try:
    import numpy as np
    import torch
    import torchcrepe
except ImportError as e:  # pragma: no cover
    raise ImportError(
        "CREPE 转写需要 torch 和 torchcrepe，请先安装：pip install torch torchcrepe"
    ) from e


def _onset_frames(x, hop):
    """能量法检测音符起点，返回 onset 帧下标列表。"""
    n = 1 + len(x) // hop
    win = hop * 5  # 50ms 窗口，足够容纳多个周期，避免 RMS 抖动
    half = win // 2
    e = np.zeros(n, dtype=np.float32)
    for i in range(n):
        c = i * hop
        seg = x[max(0, c - half): c + half]
        if len(seg):
            e[i] = float(np.sqrt(np.mean(seg ** 2)))
    if e.max() > 1e-8:
        e = e / e.max()
    e = np.convolve(e, np.ones(5) / 5, mode="same")

    onsets = []
    armed = True  # 只有能量回落后才允许触发下一次 onset
    for i in range(1, n):
        if armed:
            local_min = e[max(0, i - 6):i].min()
            if e[i] > local_min + 0.10:
                onsets.append(i)
                armed = False
        else:
            local_max = e[max(0, i - 6):i].max()
            if e[i] < local_max - 0.10:
                armed = True
    return onsets


def transcribe(samples, rate):
    """list[float] + 采样率 -> list[Note]（音高 MIDI 0-127 或 None，时长秒）。"""
    if not samples or rate < 2000:
        raise AudioInputError("缺少可用于转写的采样点")

    x = np.asarray(samples, dtype=np.float32)
    hop = max(rate // 100, 1)
    pitch, periodicity = torchcrepe.predict(
        torch.from_numpy(x).unsqueeze(0),
        rate,
        hop_length=hop,
        fmin=80,
        fmax=1000,
        model="full",
        device="cpu",
        batch_size=2048,
        return_periodicity=True,
    )
    pitch = pitch.numpy().squeeze()
    periodicity = periodicity.numpy().squeeze()
    frame_sec = hop / rate

    onsets = [o for o in _onset_frames(x, hop) if 3 < o < len(pitch)]
    boundaries = [0] + onsets + [len(pitch)]

    notes = []
    for a, b in zip(boundaries[:-1], boundaries[1:]):
        if b <= a:
            continue
        seg_p = pitch[a:b]
        seg_per = periodicity[a:b]
        voiced = [
            float(seg_p[j])
            for j in range(len(seg_p))
            if seg_per[j] > 0.5 and not math.isnan(float(seg_p[j])) and seg_p[j] > 0
        ]
        dur = (b - a) * frame_sec
        if not voiced:
            notes.append(Note(None, dur))
        else:
            midis = sorted(round(69 + 12 * math.log2(f / 440)) for f in voiced)
            mid = midis[len(midis) // 2]
            mid = max(0, min(127, mid))
            notes.append(Note(mid, dur))

    if all(n.pitch is None for n in notes):
        raise AudioInputError("没有识别出稳定音高，请重新哼唱")
    return notes
