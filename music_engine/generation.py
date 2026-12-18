# -*- coding: utf-8 -*-
"""开发要求：保留输入主题，续写至指定总时长，输出仅含单声部音符。

阶段 3（浅规则版 v2）：
- 保留输入主题，完整放在成品开头；
- 从主题里截取约 4~6 秒的"动机"（保留哼唱的自然节奏）；
- 在主题音阶内做"模进 / 倒影 / 节奏变化"生成若干乐句；
- 乐句之间加入呼吸停顿；
- 结尾预留一小段做"收尾"：上邻音引导回主音，主音拉长，增强结束感；
- 所有续写音都落在主题音阶内，不跑调。

后续模型版（v3）在此替换，需另行试听验证主题保留、乐句发展和风格区分。
禁止将原始人声或伴奏混入成品。
"""
from .synthesis import Note

# 每种风格的乐句计划：每个元素为 (级进步数, 节奏倍率, 是否倒影)。
_PLANS = {
    "baseline": ((1, 1.0, False), (-1, 1.0, False), (0, 1.0, True), (-1, 1.0, False)),
    "calm": ((1, 1.4, False), (-1, 1.4, False), (0, 1.6, True)),
    "bright": ((2, 0.8, False), (1, 0.8, False), (-1, 0.8, True)),
}

# 乐句之间的呼吸时长（秒）
_REST = {"baseline": 0.4, "calm": 0.6, "bright": 0.25}

# 收尾时主音拉长的时长（秒）
_HOLD = {"baseline": 1.2, "calm": 1.6, "bright": 1.0}

# 收尾段总长（秒）：预留这段时间做"上邻音 -> 主音"的终止式
_ENDING = 3.0

# 动机截取参数：累计约 4 秒或最多 12 个音
_MOTIF_MIN_SEC = 4.0
_MOTIF_MAX_NOTES = 12


def _voiced(theme):
    """提取所有有音高的 (pitch, seconds)，忽略休止。"""
    return [(n.pitch, n.seconds) for n in theme if n.pitch is not None]


def _transpose(pitch, pcs, step, tonic):
    """在主题音阶内把音高移动 step 个级进，选最靠近原音高的八度。"""
    degree = pcs.index(pitch % 12)
    pc = pcs[(degree + step) % len(pcs)]
    octave = pitch // 12
    candidates = []
    for offset in (-1, 0, 1):
        cand = pc + 12 * (octave + offset)
        if 0 <= cand <= 127:
            candidates.append(cand)
    if not candidates:
        return max(0, min(127, pitch))
    return min(candidates, key=lambda c: (abs(c - pitch), abs(c - tonic)))


def _snap(target, pcs, tonic):
    """把倒影得到的目标音高吸附到主题音阶内最近、最靠近主音的音。"""
    lo, hi = max(0, target - 13), min(127, target + 13)
    candidates = [p for p in range(lo, hi + 1) if p % 12 in pcs]
    if not candidates:
        return max(0, min(127, target))
    return min(candidates, key=lambda p: (abs(p - target), abs(p - tonic)))


def _transform(pitch, step, invert, pcs, tonic):
    """对单个音高做级进或倒影，保证结果仍在主题音阶内。"""
    if invert:
        return _snap(2 * tonic - pitch, pcs, tonic)
    return _transpose(pitch, pcs, step, tonic)


def _motif(voiced):
    """取主题开头约 4~6 秒、最多 12 个音的自然乐句作为动机。"""
    out = []
    total = 0.0
    for item in voiced:
        out.append(item)
        total += item[1]
        if total >= _MOTIF_MIN_SEC or len(out) >= _MOTIF_MAX_NOTES:
            break
    return out


def _variant(motif, step, tempo, invert, pcs, tonic):
    """把动机变成一个乐句：(音高, 秒) 列表，句尾音稍拉长形成停顿感。"""
    notes = []
    for i, (pitch, duration) in enumerate(motif):
        p = _transform(pitch, step, invert, pcs, tonic)
        d = duration * tempo
        if i == len(motif) - 1:
            d *= 1.3
        notes.append((p, d))
    return notes


def _trim(notes, budget):
    """把 (音高, 秒) 列表按预算截断成 Note 列表，最后一个音只保留剩余部分。"""
    out = []
    left = budget
    for pitch, duration in notes:
        if left <= 1e-8:
            break
        seconds = min(duration, left)
        out.append(Note(pitch, seconds))
        left -= seconds
    return out


def _append_ending(melody, length, tonic, pcs, hold):
    """追加一段"上邻音 -> 主音"的收尾，主音拉长。"""
    lead = length - hold
    lead_pitch = _transpose(tonic, pcs, 1, tonic)
    if lead > 1e-8 and lead_pitch != tonic:
        melody.append(Note(lead_pitch, lead))
        melody.append(Note(tonic, hold))
    else:
        melody.append(Note(tonic, length))


def extend(theme: list[Note], style: str, target_seconds: int) -> list[Note]:
    """返回包含原主题的完整 list[Note]，每项时长单位秒，不修改输入。

    空主题、全休止、未知风格或目标短于主题时抛 ValueError。
    """
    if style not in _PLANS:
        raise ValueError("未实现此续写风格")
    if not any(note.pitch is not None for note in theme):
        raise ValueError("缺少有效主题")
    remaining = target_seconds - sum(note.seconds for note in theme)
    if remaining < -1e-8:
        raise ValueError("目标时长短于主题")

    melody = list(theme)
    if remaining <= 1e-8:
        return melody

    voiced = _voiced(theme)
    tonic = voiced[-1][0]  # 主题最后一个音当作主音
    pcs = sorted({p % 12 for p, _ in voiced})
    motif = _motif(voiced)

    plan = _PLANS[style]
    rest = _REST[style]
    hold = _HOLD[style]

    # 主题已经接近目标时长，只剩很短的尾巴：直接做一个小收尾。
    if remaining <= _ENDING:
        _append_ending(melody, remaining, tonic, pcs, hold)
        return melody

    # 正文续写：生成若干乐句，直到足够填满"正文部分"（总时长 - 收尾段）。
    budget = remaining - _ENDING
    cont = []
    phrase = 0
    while True:
        step, tempo, invert = plan[phrase % len(plan)]
        cont.extend(_variant(motif, step, tempo, invert, pcs, tonic))
        cont.append((None, rest))
        phrase += 1
        if sum(d for _, d in cont) >= budget:
            break

    melody.extend(_trim(cont, budget))
    _append_ending(melody, _ENDING, tonic, pcs, hold)
    return melody
