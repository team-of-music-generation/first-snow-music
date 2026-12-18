"""开发要求：调度预处理、转写、续写和合成。只传递内存数据，错误交给任务层。

demo 保留固定样例。baseline/calm/bright 依次调用四个接口，任何阶段失败即停止。
转写后先做音准校正（可关），再续写：优先用 MIDI-GPT（模型版），未安装
midigpt 或缺少模型文件时自动回退到规则版 generation.extend。

转写优先级：transcpybe（终版）-> CREPE（阶段 2 旧版）-> FFT（基线）。
"""
from .pitch_correction import pitch_correct
from .preprocessing import decode
from .synthesis import Note, synthesize
try:
    from .transcription_transcpybe import transcribe
except ImportError:
    try:
        from .transcription_crepe import transcribe
    except ImportError:
        from .transcription import transcribe
try:
    from .generation_midigpt import extend
except ImportError:
    from .generation import extend

# 已开放的风格（与 backend/models.py 的 Style 对齐）
STYLES = ("baseline", "calm", "bright")


def generate(audio: bytes, style: str = "demo") -> bytes:
    """输入文件 bytes 和模式名，返回 30 秒、16 kHz、单声道、16 位 WAV bytes。

    解码失败或无可识别音高时抛 AudioInputError。未注册模式抛 ValueError。
    """
    if style == "demo":
        # 固定演示旋律只用于检查任务和音频链路。
        pitches = [
            60, 64, 67, 69, 67, 64, 62, None,
            62, 65, 69, 72, 71, 67, 64, None,
            64, 67, 72, 74, 72, 69, 67, 64,
            65, 69, 67, 62, 60, None,
        ]
        return synthesize([Note(pitch, 1.0) for pitch in pitches])

    if style not in STYLES:
        raise ValueError("未知生成模式")
    samples, rate = decode(audio)
    theme = transcribe(samples, rate)
    theme = pitch_correct(theme)
    melody = extend(theme, style, target_seconds=30)
    return synthesize(melody)
