"""开发要求：对上传内容做受限解码，避免用文件扩展名代替格式校验。

返回 (samples, sample_rate)。samples 是单声道归一化浮点数列表，sample_rate
是每秒采样点数。单人、无伴奏由用户保证，当前只做静音与时长检查。
"""
import os
import subprocess
import tempfile

import numpy as np

RATE = 16000


class AudioInputError(ValueError):
    """可以安全展示给上传者的输入错误，不包含文件路径和解码器日志。"""


def decode(audio: bytes) -> tuple[list[float], int]:
    """WAV / MP3 / M4A 文件字节 → (list[float], 16000)，样值在 [-1, 1] 内。

    格式错误、非 5–15 秒、静音抛 AudioInputError。缺失解码器等环境错误向上抛出。
    """
    if audio.startswith(b"RIFF") and audio[8:12] == b"WAVE":
        fmt = "wav"
    elif audio.startswith(b"ID3") or (len(audio) > 1 and audio[0] == 255 and audio[1] & 224 == 224):
        fmt = "mp3"
    elif len(audio) > 8 and audio[4:8] == b"ftyp":
        # 手机录音常见的 M4A（AAC 封装在 MP4/MOV 容器里）
        fmt = "mp4"
    else:
        raise AudioInputError("音频格式无效，请使用 WAV、MP3 或 M4A")

    # 流式 WAV 可能用 0xffffffff 表示尚未知晓的长度。此时以解码后的样本数为准。
    streaming_wav = fmt == "wav" and audio[4:8] == b"\xff" * 4
    strict = [] if streaming_wav else ["-xerror"]
    try:
        if fmt == "mp4":
            # MP4/M4A 的 moov 元数据通常在文件末尾，无法从标准输入顺序读取，
            # 所以先落临时文件，再交给 ffmpeg。
            with tempfile.NamedTemporaryFile(suffix=".m4a", delete=False) as tmp:
                tmp.write(audio)
                tmp_path = tmp.name
            try:
                result = subprocess.run(
                    ["ffmpeg", "-v", "error", *strict,
                     "-i", tmp_path, "-t", "16", "-ac", "1", "-ar", str(RATE),
                     "-f", "s16le", "pipe:1"],
                    capture_output=True, check=True, timeout=10,
                )
            finally:
                os.remove(tmp_path)
        else:
            # 解码最多 16 秒，足以识别超长输入。仅允许从标准输入读取。
            result = subprocess.run(
                ["ffmpeg", "-v", "error", *strict, "-protocol_whitelist", "pipe",
                 "-f", fmt, "-i", "pipe:0", "-t", "16", "-ac", "1", "-ar", str(RATE),
                 "-f", "s16le", "pipe:1"],
                input=audio, capture_output=True, check=True, timeout=10,
            )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise AudioInputError("音频解码失败，请重新录制") from exc

    samples = np.frombuffer(result.stdout, dtype="<i2").astype(float) / 32768
    # 流式解码 MP3 时尾部可能有编码填充，最多容许约两个音频帧。
    allowance = RATE // 10 if fmt == "mp3" else 0
    if not 5 * RATE <= len(samples) <= 15 * RATE + allowance:
        raise AudioInputError("请上传 5–15 秒的录音")
    samples = samples[:15 * RATE]
    if np.max(np.abs(samples)) < 0.005:
        raise AudioInputError("未检测到有效声音，请靠近麦克风重录")
    return samples.tolist(), RATE
