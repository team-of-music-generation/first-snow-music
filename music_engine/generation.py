"""开发要求：保留输入主题，续写至指定总时长，输出仅含单声部音符。

baseline 用移调和反向排列验证接口。后续模型在此替换，需另行试听验证
主题保留、乐句发展和风格区分。禁止将原始人声或伴奏混入成品。
"""
from .synthesis import Note


def extend(theme: list[Note], style: str, target_seconds: int) -> list[Note]:
    """返回包含原主题的完整 list[Note]，每项时长单位秒，不修改输入。

    空主题、全休止、未知风格或目标短于主题时抛 ValueError。
    """
    if style != "baseline":
        raise ValueError("未实现此续写风格")
    if not any(note.pitch is not None for note in theme):
        raise ValueError("缺少有效主题")
    remaining = target_seconds - sum(note.seconds for note in theme)
    if remaining < -1e-8:
        raise ValueError("目标时长短于主题")
    melody = list(theme)
    phrase = 0
    shifts = (2, -3, 5, 0)
    while remaining > 1e-8:
        shift = shifts[phrase % len(shifts)]
        phrase_notes = reversed(theme) if phrase % 2 == 0 else theme
        for note in phrase_notes:
            pitch = None if note.pitch is None else min(127, max(0, note.pitch + shift))
            duration = min(note.seconds, remaining)
            melody.append(Note(pitch, duration))
            remaining -= duration
            if remaining <= 1e-8:
                break
        phrase += 1
    return melody
