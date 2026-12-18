# -*- coding: utf-8 -*-
"""MIDI-GPT 续写（阶段 3 v2 模型版）。

流程：
1. 把哼唱转写出的单声部音符转成 MIDI 小节（仅作上下文）；
2. 交给 MIDI-GPT 续写剩余小节；
3. 成品 = 原主题逐字保留 + 模型续写的小节（转回单声部 Note）。

模型或包不可用时在 import 阶段抛 ImportError，由 pipeline 回退到规则版。

设计约定：
- 输入用 120 BPM、4/4 拍、480 PPQ，一小节 = 1920 ticks = 2 秒；
- 模型内部会用自己的分辨率（1920 PPQ）编码，读回时按结果实际分辨率换算；
- 总时长为整数个小节（30 秒 = 15 小节），保证成品时长精确；
- 只输出单声部旋律：模型偶尔给出的和弦/重叠音会被拍平成一条线；
- 模型输出的"超短音/超短空隙"（量化噪声）会被平滑掉。
"""
import math
import os
from pathlib import Path

from .synthesis import Note

try:
    from midigpt import Score, Track, Bar, Note as MNote
    from midigpt.inference import InferenceEngine, GenerationRequest, InferenceConfig, TrackPrompt
except ImportError as e:  # pragma: no cover
    raise ImportError('MIDI-GPT 续写需要 midigpt 包：pip install "midigpt[inference]"') from e

_MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
_MODEL_PRIORITY = ("yellow_medium-final.safetensors", "yellow_small-final.safetensors")
# 拒绝明显不完整的模型文件（下载中断留下的残片）
_MIN_MODEL_BYTES = {"yellow_medium-final.safetensors": 300_000_000, "yellow_small-final.safetensors": 50_000_000}


def _resolve_model_path():
    env = os.environ.get("SNOW_MIDIGPT_MODEL")
    if env:
        return Path(env)
    for name in _MODEL_PRIORITY:
        candidate = _MODELS_DIR / name
        if candidate.is_file() and candidate.stat().st_size >= _MIN_MODEL_BYTES[name]:
            return candidate
    return _MODELS_DIR / _MODEL_PRIORITY[0]


_MODEL_PATH = _resolve_model_path()
if not _MODEL_PATH.is_file():  # pragma: no cover
    raise ImportError(f"MIDI-GPT 模型文件不存在：{_MODEL_PATH}")

# 输入侧节奏常量（我们喂给模型时用）
RESOLUTION = 480
TEMPO_US = 500000            # 每拍微秒（120 BPM）
BEATS_PER_BAR = 4
BAR_TICKS = RESOLUTION * BEATS_PER_BAR   # 1920 ticks / 小节
BAR_SECONDS = BEATS_PER_BAR * TEMPO_US / 1_000_000  # 2.0 秒 / 小节
TICKS_PER_SEC = BAR_TICKS / BAR_SECONDS   # 960.0

# 平滑参数
MIN_NOTE_SEC = 0.12
MIN_REST_SEC = 0.08

_STYLE_PARAMS = {
    "baseline": (0.9, 0.95),
    "calm": (0.85, 0.95),
    "bright": (1.0, 0.95),
}

_engine = None


def _get_engine():
    global _engine
    if _engine is None:
        _engine = InferenceEngine.from_checkpoint(_MODEL_PATH)
    return _engine


def _pick_model_dim(total_bars):
    return 8 if total_bars > 4 else 4


def _theme_to_score(theme, theme_bars, total_bars):
    """把单声部主题塞进前 theme_bars 个小节，后面留 total_bars-theme_bars 个空小节。"""
    bar_notes = [[] for _ in range(theme_bars)]
    cursor = 0

    for note in theme:
        if note.pitch is None:
            cursor += round(note.seconds * TICKS_PER_SEC)
            continue
        onset = cursor
        dur = max(1, round(note.seconds * TICKS_PER_SEC))
        while dur > 0 and onset // BAR_TICKS < theme_bars:
            bar_idx = onset // BAR_TICKS
            bar_start = bar_idx * BAR_TICKS
            bar_end = bar_start + BAR_TICKS
            seg_end = min(onset + dur, bar_end)
            seg_dur = seg_end - onset
            if seg_dur > 0:
                bar_notes[bar_idx].append(MNote(note.pitch, 80, onset - bar_start, seg_dur))
            dur -= seg_dur
            onset = seg_end
        cursor += max(1, round(note.seconds * TICKS_PER_SEC))

    bars = [Bar(notes=bar_notes[i]) for i in range(theme_bars)]
    bars += [Bar() for _ in range(total_bars - theme_bars)]
    return Score(tracks=[Track(bars=bars)], resolution=RESOLUTION, tempo=TEMPO_US)


def _smooth(notes):
    """合并超短休止（连奏）与超短音（去爆音），保持总时长不变。"""
    out = []
    for n in notes:
        if n.pitch is None:
            if n.seconds < MIN_REST_SEC and out:
                prev = out[-1]
                out[-1] = Note(prev.pitch, prev.seconds + n.seconds)
            else:
                out.append(n)
        else:
            if n.seconds < MIN_NOTE_SEC:
                if out:
                    prev = out[-1]
                    out[-1] = Note(prev.pitch, prev.seconds + n.seconds)
                else:
                    out.append(Note(None, n.seconds))
            else:
                out.append(n)
    return out


def _bars_to_notes(score, start_bar, end_bar):
    """把 [start_bar, end_bar) 小节的音符转成单声部 Note 列表（相对秒，起点为 0）。

    注意：结果可能用与输入不同的分辨率（yellow_small 为 1920 PPQ），
    一律按 score.resolution / score.tempo 换算，不能硬套输入侧常量。
    """
    res = score.resolution
    ticks_per_sec = res / (score.tempo / 1_000_000)

    # 计算 start_bar 之前的累计 tick（用于换算相对秒）
    prefix_ticks = 0
    for i in range(start_bar):
        bar = score.tracks[0].bars[i]
        num = bar.ts_numerator or 4
        den = bar.ts_denominator or 4
        prefix_ticks += res * 4 * num // den

    events = []  # (相对onset秒, 时长秒, pitch)
    bar_start = prefix_ticks
    for bar_idx in range(start_bar, end_bar):
        bar = score.tracks[0].bars[bar_idx]
        num = bar.ts_numerator or 4
        den = bar.ts_denominator or 4
        bar_ticks = res * 4 * num // den
        bar_end = (bar_start + bar_ticks) / ticks_per_sec
        for n in bar.notes:
            onset = (bar_start + n.onset_ticks) / ticks_per_sec
            dur = n.duration_ticks / ticks_per_sec
            # 不允许音符越过所在小节边界，避免与下一小节重叠、导致总时长超出
            dur = min(dur, bar_end - onset)
            if dur > 0:
                events.append((onset - prefix_ticks / ticks_per_sec, dur, n.pitch))
        bar_start += bar_ticks

    total = (bar_start - prefix_ticks) / ticks_per_sec

    events.sort(key=lambda e: (e[0], e[2]))
    notes = []
    cursor = 0.0
    for onset, dur, pitch in events:
        if onset < cursor - 1e-6:
            continue
        if onset > cursor + 1e-6:
            notes.append(Note(None, onset - cursor))
        notes.append(Note(max(0, min(127, pitch)), dur))
        cursor = onset + dur
    notes = _smooth(notes)
    if total - cursor > 1e-6:
        notes.append(Note(None, total - cursor))
    return notes


def _fit_target(notes: list[Note], target: float) -> list[Note]:
    """把音符序列裁剪/补齐到精确 target 秒，保证成品时长契约（30 秒）。"""
    out = []
    acc = 0.0
    for n in notes:
        if acc + n.seconds > target + 1e-6:
            rem = target - acc
            if rem > 1e-6:
                out.append(Note(n.pitch, rem))
            acc = target
            break
        out.append(n)
        acc += n.seconds
    if acc < target - 1e-6:
        out.append(Note(None, target - acc))
    return out


def _seam_shift(theme: list[Note], cont: list[Note]) -> list[Note]:
    """把续写整体上/下移八度，让续写首音尽量靠近主题末音，转接更自然。"""
    last = next((n.pitch for n in reversed(theme) if n.pitch is not None), None)
    first = next((n.pitch for n in cont if n.pitch is not None), None)
    if last is None or first is None:
        return cont
    best_shift, best_dist = 0, abs(first - last)
    for shift in (-12, 12):
        d = abs(first + shift - last)
        if d < best_dist:
            best_shift, best_dist = shift, d
    if best_shift == 0:
        return cont
    return [
        Note(max(0, min(127, n.pitch + best_shift)), n.seconds) if n.pitch is not None else n
        for n in cont
    ]


MAJOR_PCS = {0, 2, 4, 5, 7, 9, 11}
MINOR_PCS = {0, 2, 3, 5, 7, 8, 10}


def _detect_mode(theme):
    """判断主题更接近大调（明亮）还是小调（忧伤）。返回 'major' / 'minor'。

    先找主音（时值最重、且偏向首尾音的音级），再看主音上方三度是大三度还是
    小三度。这样能区分"自然小调"与其"关系大调"（二者音级集合完全相同）。
    """
    voiced = [(n.pitch, n.seconds) for n in theme if n.pitch is not None]
    if len(voiced) < 3:
        return "major"
    weight = {}
    first_pc = voiced[0][0] % 12
    last_pc = voiced[-1][0] % 12
    for p, d in voiced:
        pc = p % 12
        weight[pc] = weight.get(pc, 0.0) + d
    # 结束音最可能是主音，起始音次之
    weight[last_pc] = weight.get(last_pc, 0.0) + 3.0
    weight[first_pc] = weight.get(first_pc, 0.0) + 2.0
    tonic = max(weight, key=weight.get)
    pcs = {p % 12 for p, _ in voiced}
    has_major3 = (tonic + 4) % 12 in pcs
    has_minor3 = (tonic + 3) % 12 in pcs
    if has_minor3 and not has_major3:
        return "minor"
    return "major"


def _constrain_register(theme, cont):
    """把续写按八度折回主题音域附近，避免续写整体偏高/偏低一个八度以上。"""
    tp = [n.pitch for n in theme if n.pitch is not None]
    cp = [n.pitch for n in cont if n.pitch is not None]
    if not tp or not cp:
        return cont
    lo, hi = min(tp), max(tp)
    med_t = sorted(tp)[len(tp) // 2]
    med_c = sorted(cp)[len(cp) // 2]
    shift = 0
    if med_c - med_t >= 9:
        shift = -12
    elif med_t - med_c >= 9:
        shift = 12
    out = []
    for n in cont:
        p = n.pitch
        if p is not None:
            p += shift
            while p > hi + 12:
                p -= 12
            while p < lo - 12:
                p += 12
            p = max(0, min(127, p))
            out.append(Note(p, n.seconds))
        else:
            out.append(n)
    return out


def extend(theme: list[Note], style: str, target_seconds: int) -> list[Note]:
    """返回包含原主题的完整 list[Note]，每项时长单位秒，不修改输入。

    主题逐字保留在开头，续写来自 MIDI-GPT。
    空主题、全休止、未知风格或目标短于主题时抛 ValueError。
    """
    if style not in _STYLE_PARAMS:
        raise ValueError("未实现此续写风格")
    if not any(note.pitch is not None for note in theme):
        raise ValueError("缺少有效主题")
    theme_total = sum(note.seconds for note in theme)
    if target_seconds < theme_total - 1e-8:
        raise ValueError("目标时长短于主题")
    if theme_total <= 1e-8:
        raise ValueError("缺少有效主题")

    total_bars = max(1, round(target_seconds / BAR_SECONDS))
    theme_bars = max(1, math.ceil(theme_total / BAR_SECONDS - 1e-9))
    if theme_bars >= total_bars:
        return list(theme)

    score = _theme_to_score(theme, theme_bars, total_bars)

    temperature, top_p = _STYLE_PARAMS[style]
    engine = _get_engine()
    request = GenerationRequest(
        tracks=[TrackPrompt(id=0, bars=list(range(theme_bars, total_bars)), autoregressive=True)],
        config=InferenceConfig(
            model_dim=_pick_model_dim(total_bars),
            mask_mode="attention",
            temperature=temperature,
            top_p=top_p,
        ),
    )
    result = engine.session(score, request).run()

    cont = _bars_to_notes(result, theme_bars, total_bars)
    cont = _seam_shift(theme, cont)
    cont = _constrain_register(theme, cont)

    # 大小调感知：小调（忧伤）的续写更慢；大调也做轻微放慢，整体避免"激昂"
    stretch = 1.3 if _detect_mode(theme) == "minor" else 1.2
    cont = [Note(n.pitch, n.seconds * stretch) for n in cont]

    melody = list(theme)
    # 主题实际时长可能不满 theme_bars 个小节，用静音补齐到小节边界，再接入续写
    gap = theme_bars * BAR_SECONDS - theme_total
    if gap > 1e-6:
        melody.append(Note(None, gap))
    melody.extend(cont)
    return _fit_target(melody, target_seconds)
