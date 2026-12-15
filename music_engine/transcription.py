"""开发要求：从单声道采样点提取一条有序主旋律，保留停顿，合并相邻同音。

当前的频谱峰值法用于接口联调，适合干净的单音。后续替换为转写模型时保持
输入、输出和时间单位一致，处理滑音、谐波误判及背景噪声。
"""
import math

import numpy as np

from .preprocessing import AudioInputError
from .synthesis import Note


def transcribe(samples: list[float], sample_rate: int) -> list[Note]:
    """返回非空 list[Note]，音高为 MIDI 整数或休止 None，秒数之和等于输入时长。

    每 100 ms 估计一次 80–1000 Hz 内的主频。全程无可用音高抛 AudioInputError。
    """
    if not samples or sample_rate < 2000:
        raise AudioInputError("缺少可用于转写的采样点")
    signal = np.asarray(samples, dtype=float)
    step = sample_rate // 10
    notes: list[Note] = []
    for start in range(0, len(signal), step):
        frame = signal[start:start + step]
        seconds = len(frame) / sample_rate
        pitch = None
        if np.max(np.abs(frame)) >= 0.005:
            spectrum = np.abs(np.fft.rfft(frame * np.hanning(len(frame)), n=sample_rate))
            frequency = int(np.argmax(spectrum))
            if 80 <= frequency <= 1000:
                pitch = round(69 + 12 * math.log2(frequency / 440))
        if notes and notes[-1].pitch == pitch:
            seconds += notes.pop().seconds
        notes.append(Note(pitch, seconds))
    if all(note.pitch is None for note in notes):
        raise AudioInputError("没有识别出稳定音高，请重新哼唱")
    return notes
