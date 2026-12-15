"""开发要求：按顺序渲染固定音色，休止符生成静音，音头音尾渐变。

Note.pitch 为 0–127 的 MIDI 整数或 None，seconds 为正数秒。
输出完整 WAV 文件字节，调用方负责保存或传输。
"""
import io
import math
import sys
import wave
from array import array
from dataclasses import dataclass


@dataclass(frozen=True)
class Note:
    pitch: int | None  # MIDI 音高，None 表示休止
    seconds: float

    def __post_init__(self) -> None:
        """构造时校验音高和时长，非法音符抛 ValueError。"""
        if self.pitch is not None and (type(self.pitch) is not int or not 0 <= self.pitch <= 127):
            raise ValueError("音高应为 0–127 的整数或 None")
        if not math.isfinite(self.seconds) or self.seconds <= 0:
            raise ValueError("音符时长应为有限正数")


def synthesize(notes: list[Note], rate: int = 16000) -> bytes:
    """list[Note] 和采样率 Hz → 单声道 PCM16 WAV bytes，默认 16000 Hz。"""
    if not notes or rate <= 0:
        raise ValueError("音符不能为空且采样率必须为正数")
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        elapsed = 0.0
        written = 0
        for note in notes:
            elapsed += note.seconds
            end = round(rate * elapsed)
            count = end - written
            written = end
            if note.pitch is None:
                wav.writeframesraw(bytes(2 * count))
                continue
            frequency = 440 * 2 ** ((note.pitch - 69) / 12)
            phase_step = math.tau * frequency / rate
            samples = array("h")
            for i in range(count):
                # 音头和音尾渐变，避免音符切换时出现爆音。
                envelope = min(1, i / (0.015 * rate), (count - i - 1) / (0.06 * rate))
                samples.append(round(9000 * envelope * math.sin(phase_step * i)))
            if sys.byteorder != "little":
                samples.byteswap()
            wav.writeframesraw(samples.tobytes())
    return output.getvalue()
