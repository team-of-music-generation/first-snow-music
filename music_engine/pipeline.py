"""开发要求：调度预处理、转写、续写和合成。只传递内存数据，错误交给任务层。

demo 保留固定样例。baseline 依次调用四个接口，任何阶段失败即停止。
"""
from .generation import extend
from .preprocessing import decode
from .synthesis import Note, synthesize
from .transcription import transcribe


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

    if style != "baseline":
        raise ValueError("未知生成模式")
    samples, rate = decode(audio)
    theme = transcribe(samples, rate)
    melody = extend(theme, style, target_seconds=30)
    return synthesize(melody)
