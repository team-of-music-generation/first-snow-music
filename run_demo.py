# -*- coding: utf-8 -*-
"""一键运行：生成 demo 演示旋律，保存为 demo_output.wav。
用法：在 PyCharm 里右键本文件 -> Run，即可在项目根目录生成 demo_output.wav。
demo 模式使用固定演示旋律，不需要录音、也不需要 FFmpeg。
"""
import os
import sys

# 保证能 import 到同项目的 music_engine（右键 Run 时一般自动生效，这里加一层保险）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from music_engine.pipeline import generate


def main() -> None:
    wav = generate(b"", "demo")  # 第一个参数是音频字节，demo 模式用不到，传空即可
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_output.wav")
    with open(out, "wb") as f:
        f.write(wav)
    print("已生成:", out)
    print("大小:", len(wav), "字节（30 秒、16 kHz、单声道、16 bit WAV）")
    print("可以用任意播放器打开试听。")


if __name__ == "__main__":
    main()
