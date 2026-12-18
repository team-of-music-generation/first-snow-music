# -*- coding: utf-8 -*-
"""transcpybe 音高转写（阶段 2 终版，替换手写 CREPE）。

用成熟开源库 transcPybe（专门做"无伴奏单声部人声转 MIDI"）：
- CREPE-tiny 逐帧音高：快（CPU 上 8~15 秒音频约 1 秒），且对弱起音敏感；
- HMM 音符解码 + 频谱通量 onset 切分：解决头号痛点"连续同音被合并"；
- 内置滑音 / 颤音 / 碎音处理、A440 音准偏移估计。

在此基础上加一层"证据驱动"后处理（_merge_spurious_splits）：
只用逐帧证据（onset / 能量 / 周期性）判断一个"可疑短音"到底是
- 真·快速音（保留），还是
- 一个长音被拆出的"尾巴 / 音头"（合并）。
这样能去掉慢歌里的"摆动动"式重复音，又不误伤快速短音与连续同音。

接口保持与 transcription.py / transcription_crepe.py 完全一致：
    transcribe(samples, rate) -> list[Note(pitch, seconds)]
transcpybe 未安装时抛 ImportError，由 pipeline 逐级回退。
"""
from __future__ import annotations

import dataclasses

from .preprocessing import AudioInputError
from .synthesis import Note

try:
    import numpy as np
    import transcpybe
    from transcpybe import TranscriptionConfig, transcribe_audio
except ImportError as e:  # pragma: no cover
    raise ImportError(
        'transcpybe 转写需要 transcpybe 包：pip install "transcpybe[crepe]"'
    ) from e


def _config(rate: int) -> TranscriptionConfig:
    """返回针对"哼唱 / 独唱"调好的转写配置。"""
    return TranscriptionConfig(
        sample_rate=rate,
        preset="rules",          # 频谱通量 onset + HMM，不依赖额外神经网络权重
        f0_backend="crepe",      # 神经音高，对弱起音更稳
        crepe_model="tiny",      # 小模型：CPU 上也很快，质量足够
        device="auto",           # 有 GPU 用 GPU，否则 CPU
        twelve_tet=True,         # 直接输出整数 MIDI
        estimate_tuning=True,    # 估计录音本身的音准中心
        pitch_reference="tuned", # 按录音自己的音准网格取整
        # 吸收"音头/滑音"造成的短暂邻音，避免一个音被拆成两个
        # （实测能去掉慢歌里的 0.1~0.16 秒碎音，又不误伤快速短音与连续同音）
        fragment_max_duration_s=0.16,
        fragment_dominance_ratio=2.0,
    )


# ---- 证据驱动后处理：合并"一个长音被拆出的碎尾巴" ----
_MERGE_MAX_SHORT_S = 0.18      # 至少有一侧短于该值才算"可疑短音"
_MERGE_MAX_PITCH_GAP = 1.0     # 音高差 <= 1 半音才可能合并
_MERGE_ENERGY_DIP_DB = 6.0     # 交界处能量下探超过该值 -> 真边界，不合并
_MERGE_PERIODICITY_FLOOR_RATIO = 0.35  # 交界处周期性低于主体中位数的该比例 -> 真边界


def _hz_to_midi(hz: float) -> float:
    if hz is None or not np.isfinite(hz) or hz <= 0:
        return float("nan")
    return 69.0 + 12.0 * np.log2(hz / 440.0)


def _merge_two(a, b):
    """把两个相邻 Note 合并成一个，时长 / 音高按权重取。"""
    total = float(a.duration + b.duration)
    if total <= 0:
        return a
    midi_float = (float(a.pitch_midi_float) * a.duration
                  + float(b.pitch_midi_float) * b.duration) / total
    pitch = max(0, min(127, int(round(midi_float))))
    base = a if a.duration >= b.duration else b
    return dataclasses.replace(
        base,
        onset=min(a.onset, b.onset),
        offset=max(a.offset, b.offset),
        pitch=pitch,
        velocity=max(a.velocity, b.velocity),
        confidence=(float(a.confidence) * a.duration + float(b.confidence) * b.duration) / total,
        loudness_db=max(float(a.loudness_db), float(b.loudness_db)),
        pitch_range_semitones=max(float(a.pitch_range_semitones), float(b.pitch_range_semitones)),
        pitch_hz=440.0 * 2.0 ** ((midi_float - 69.0) / 12.0),
        pitch_midi_float=midi_float,
        hmm_pitch=pitch,
        start_frame=min(a.start_frame, b.start_frame),
        end_frame=max(a.end_frame, b.end_frame),
        measure_from_frame=base.measure_from_frame,
    )


def _real_boundary(a, b, track, onset_times, hop_s) -> bool:
    """判断 a/b 交界处是否是"真的一个新音"。

    证据优先级：
    1. b 的起点附近有频谱通量 onset 峰 -> 真攻击（如"啦-啦"的连续同音），不合并。
    2. 交界处能量明显下探（相对整段主体）-> 真攻击，不合并。
    3. 交界处周期性明显下探 -> 真攻击，不合并。
    三者都没有 -> 更像长音被拆出的尾巴，可合并。
    """
    # 1) onset 峰保护
    if onset_times is not None and onset_times.size:
        if float(np.min(np.abs(onset_times - b.onset))) <= 2.0 * hop_s + 1e-9:
            return True

    lo = max(0, int(a.end_frame))
    hi = min(int(track.n_frames) - 1, int(b.start_frame))
    body_lo = max(0, int(a.start_frame))
    body_hi = min(int(track.n_frames) - 1, int(b.end_frame))
    if body_hi <= body_lo:
        return False

    # 2) 能量下探
    body_loud = track.loudness_db[body_lo:body_hi + 1]
    body_loud = body_loud[np.isfinite(body_loud)]
    if body_loud.size and hi >= lo:
        bound_loud = track.loudness_db[lo:hi + 1]
        bound_loud = bound_loud[np.isfinite(bound_loud)]
        if bound_loud.size:
            body_med = float(np.median(body_loud))
            bound_min = float(np.min(bound_loud))
            if np.isfinite(body_med) and body_med - bound_min > _MERGE_ENERGY_DIP_DB:
                return True

    # 3) 周期性下探
    body_per = track.periodicity[body_lo:body_hi + 1]
    body_per = body_per[np.isfinite(body_per)]
    if body_per.size and hi >= lo:
        bound_per = track.periodicity[lo:hi + 1]
        bound_per = bound_per[np.isfinite(bound_per)]
        if bound_per.size:
            body_med = float(np.median(body_per))
            bound_min = float(np.min(bound_per))
            if body_med > 1e-3 and bound_min < _MERGE_PERIODICITY_FLOOR_RATIO * body_med:
                return True
    return False


def _merge_spurious_splits(result):
    """返回 (合并后的 transcpybe Note 列表, 合并次数)。"""
    notes = list(result.notes)
    track = result.f0_track
    onset_times = result.onsets.times if result.onsets is not None else None
    hop_s = (track.times[1] - track.times[0]) if track.n_frames > 1 else 0.01
    merged_count = 0

    changed = True
    while changed:
        changed = False
        out = []
        i = 0
        n = len(notes)
        while i < n:
            if i + 1 >= n:
                out.append(notes[i])
                i += 1
                continue
            a, b = notes[i], notes[i + 1]
            gap = abs(float(a.pitch) - float(b.pitch))
            shorter = min(float(a.duration), float(b.duration))
            if (gap <= _MERGE_MAX_PITCH_GAP and shorter < _MERGE_MAX_SHORT_S
                    and not _real_boundary(a, b, track, onset_times, hop_s)):
                out.append(_merge_two(a, b))
                i += 2
                merged_count += 1
                changed = True
                continue
            out.append(a)
            i += 1
        notes = out

    return notes, merged_count


def transcribe(samples: list[float], rate: int) -> list[Note]:
    """list[float] + 采样率 -> list[Note]（MIDI 整数或 None，秒数之和等于输入时长）。"""
    if not samples or rate < 2000:
        raise AudioInputError("缺少可用于转写的采样点")

    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    result = transcribe_audio(audio, _config(rate))
    total = len(audio) / rate

    notes, _ = _merge_spurious_splits(result)

    events = []
    for n in notes:
        onset = float(n.onset)
        offset = float(n.offset)
        pitch = None if n.pitch is None else int(n.pitch)
        if pitch is not None and not 0 <= pitch <= 127:
            pitch = max(0, min(127, pitch))
        if offset <= onset:
            continue
        events.append((onset, offset, pitch))
    events.sort(key=lambda e: e[0])

    # 把稀疏的 (onset, offset, pitch) 补成覆盖整段的密集 Note 序列，空隙为休止
    out: list[Note] = []
    cursor = 0.0
    for onset, offset, pitch in events:
        onset = max(0.0, min(onset, total))
        offset = max(onset, min(offset, total))
        if offset <= onset + 1e-6:
            continue
        if onset < cursor:  # 与前一音符重叠时，只取未重叠的部分
            onset = cursor
        if offset <= onset + 1e-6:
            continue
        if onset > cursor + 1e-3:
            out.append(Note(None, onset - cursor))
        out.append(Note(pitch, offset - onset))
        cursor = offset
    if total > cursor + 1e-3:
        out.append(Note(None, total - cursor))

    if not out or all(n.pitch is None for n in out):
        raise AudioInputError("没有识别出稳定音高，请重新哼唱")
    return out
