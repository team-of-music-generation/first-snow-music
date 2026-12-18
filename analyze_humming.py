# -*- coding: utf-8 -*-
"""真人哼唱最终验收工具（开发者 C 用）。

用法：
    python analyze_humming.py <wav路径> <歌名> [--style baseline]
    python analyze_humming.py <wav路径> "<do re mi 序列>" [--style calm]

输出四部分：
1) 转写原始序列（引擎看到的）
2) 修音后序列
3) 音准对比（自动找最佳移调，逐音给"对/差半音/错"）
4) 续写结构（主题/续写/转接缝隙/调内比例/音域/大跳）
并生成 <同名>_续写.wav 供试听。
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from music_engine.preprocessing import decode
from music_engine.pitch_correction import pitch_correct
from music_engine.synthesis import Note, synthesize
from music_engine.transcription_transcpybe import transcribe
try:
    from music_engine.generation_midigpt import extend
except ImportError:
    from music_engine.generation import extend

SONGS = {
    "小星星": [60, 60, 67, 67, 69, 69, 67, 65, 65, 64, 64, 62, 62, 60],
    "两只老虎": [60, 62, 64, 60, 60, 62, 64, 60, 64, 65, 67, 64, 65, 67,
                 67, 69, 67, 65, 64, 60, 67, 69, 67, 65, 64, 60, 60, 67,
                 60, 60, 67, 60],
    "音阶": [60, 62, 64, 65, 67, 69, 71, 72, 71, 69, 67, 65, 64, 62, 60],
}

MAJOR = {0, 2, 4, 5, 7, 9, 11}
MINOR = {0, 2, 3, 5, 7, 8, 10}


def parse_melody(text):
    text = text.strip()
    if text in SONGS:
        return SONGS[text]
    do_map = {"do": 0, "re": 2, "mi": 4, "fa": 5, "sol": 7, "la": 9, "si": 11}
    out = []
    for tok in text.replace("，", " ").replace(",", " ").split():
        tok = tok.lower()
        base = do_map.get(tok)
        if base is None:
            raise SystemExit(f"无法解析音名：{tok}（支持 do/re/mi/fa/sol/la/si）")
        out.append(60 + base)
    return out


def best_shift(got, expect):
    # 在 ±2 个八度内找整体移调，允许用户用任意调/八度哼唱
    best_err, best_shift = 1e9, 0
    for shift in range(-24, 25):
        n = min(len(got), len(expect))
        err = sum(abs(got[i] - (expect[i] + shift)) for i in range(n))
        if err < best_err:
            best_err, best_shift = err, shift
    return best_shift, best_err


def key_of(notes):
    voiced = [n for n in notes if n is not None]
    if not voiced:
        return None, 0.0
    hist = {}
    for p in voiced:
        hist[p % 12] = hist.get(p % 12, 0) + 1
    total = sum(hist.values())
    best = max((sum(1 for pc in hist if (pc + sh) % 12 in MAJOR) / len(hist), sh, "大调") for sh in range(12))
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wav", type=Path)
    ap.add_argument("melody", help="歌名(小星星/两只老虎/音阶) 或 do re mi 序列")
    ap.add_argument("--style", default="baseline")
    args = ap.parse_args()

    expect = parse_melody(args.melody)
    audio = args.wav.read_bytes()
    samples, rate = decode(audio)
    theme_raw = transcribe(samples, rate)
    theme = pitch_correct(theme_raw)

    raw_p = [n.pitch for n in theme_raw if n.pitch is not None]
    cor_p = [n.pitch for n in theme if n.pitch is not None]

    print("=" * 60)
    print(f"样本：{args.wav.name}   时长：{len(samples)/rate:.2f}s")
    print("1) 转写原始序列：", raw_p)
    print("2) 修音后序列：  ", cor_p)

    # 音准对比
    shift, err = best_shift(cor_p, expect)
    n = min(len(cor_p), len(expect))
    marks = []
    for i in range(n):
        d = cor_p[i] - (expect[i] + shift)
        if d == 0:
            marks.append("对")
        elif abs(d) == 1:
            marks.append("差半音")
        else:
            marks.append("错")
    correct = sum(1 for m in marks if m == "对")
    print("-" * 60)
    print(f"3) 音准对比（最佳移调 +{shift}，对齐 {n}/{len(expect)} 个音）")
    print(f"   正确 {correct}/{n}（{correct/n*100:.0f}%），差半音 {sum(1 for m in marks if m=='差半音')} 个，错 {sum(1 for m in marks if m=='错')} 个")
    if len(cor_p) != len(expect):
        print(f"   ⚠ 音数不同：哼出 {len(cor_p)} 个，标准 {len(expect)} 个")
    for i in range(n):
        if marks[i] != "对":
            print(f"   第{i+1:2d}音：标准 {expect[i]+shift:3d}，引擎 {cor_p[i]:3d}（{marks[i]}）")

    # 续写
    melody = extend(theme, args.style, 30)
    out_path = args.wav.with_name(args.wav.stem + "_续写.wav")
    out_path.write_bytes(synthesize(melody))

    # 找主题与续写的分界：主题结束后的补齐休止
    theme_total = sum(n.seconds for n in theme)
    bar = 2.0
    gap = (int((theme_total + bar - 1e-9) // bar) * bar) - theme_total
    cont_start = theme_total + gap

    theme_notes = [(n.pitch, n.seconds) for n in theme]
    cont = []
    acc = 0.0
    for n in melody:
        if acc + n.seconds > cont_start + 1e-6 and acc < cont_start - 1e-6:
            rem = cont_start - acc
            cont.append((n.pitch, n.seconds - rem))
        elif acc >= cont_start - 1e-6:
            cont.append((n.pitch, n.seconds))
        acc += n.seconds
    cont_p = [p for p, _ in cont if p is not None]

    last_theme = None
    for p, _ in reversed(theme_notes):
        if p is not None:
            last_theme = p
            break
    first_cont = next((p for p in cont_p if p is not None), None)

    print("-" * 60)
    print(f"4) 续写结构（style={args.style}，成品精确 30 秒）")
    print(f"   主题 {len(cor_p)} 音 + 补齐休止 {gap:.2f}s → 续写 {len(cont_p)} 音")
    if last_theme is not None and first_cont is not None:
        print(f"   转接：主题末音 {last_theme} → 续写首音 {first_cont}（音程 {first_cont-last_theme:+d} 半音，缝隙约 {gap:.2f}s）")
    if cont_p:
        key_score, ksh, kname = key_of(cor_p)
        in_key = sum(1 for p in cont_p if (p - ksh) % 12 in (MAJOR if kname == "大调" else MINOR))
        leaps = [abs(cont_p[i+1]-cont_p[i]) for i in range(len(cont_p)-1)]
        big = [l for l in leaps if l > 12]
        print(f"   续写音域 {min(cont_p)}~{max(cont_p)}，大跳(>12半音) {len(big)} 处，调内比例 {in_key}/{len(cont_p)}（按主题 {kname}）")
        print(f"   续写序列：{cont_p}")
    print(f"   已生成试听文件：{out_path}")
    print("=" * 60)


if __name__ == "__main__":
    main()
