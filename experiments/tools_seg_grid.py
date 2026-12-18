# -*- coding: utf-8 -*-
"""切分参数网格实验：验证 p_self / merge_same_pitch_gap_s / min_note_duration_s。

用三关护栏：
1) 合成标准答案不退化
2) 快速短音样本音数不明显减少
3) 真人素材"同音拆两半"减少
"""
import sys, dataclasses, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, r"D:\Develop software\Pycharm-Projects\py_project01\first-snow-music-v2")

import numpy as np
from pathlib import Path
from music_engine.preprocessing import decode
from transcpybe import TranscriptionConfig, transcribe_audio

SAMPLE = Path(r"C:\Users\z2331\Desktop\sample")

# 合成标准答案
SYNTH = {
    "合成_音阶.wav": [60, 62, 64, 65, 67, 69, 71, 72, 71, 69, 67, 65, 64, 62, 60],
    "合成_小星星.wav": [60, 60, 67, 67, 69, 69, 67, 65, 65, 64, 64, 62, 62, 60],
    "合成_两只老虎.wav": [60, 62, 64, 60, 60, 62, 64, 60, 64, 65, 67, 64, 65, 67, 67, 69, 67, 65, 64, 60, 67, 69, 67, 65, 64, 60, 60, 67, 60, 60, 67, 60],
    "合成_跳进.wav": [60, 67, 64, 71, 67, 72, 69, 65, 62, 67, 71, 60],
}
FAST = "sample7_快速短音.wav"          # 真人快速短音，baseline 26 音
REAL = {
    "100种生活": SAMPLE / "sample11.m4a" / "卢广仲-《100种生活》哼唱.m4a",
    "如果可以": SAMPLE / "霍里山大道 3.m4a" / "韦礼安-《如果可以》.m4a",
    "一直很安静": SAMPLE / "霍里山大道.m4a" / "阿桑-《一直很安静》.m4a",
}


def base_config(rate=16000, **kw):
    d = dict(
        sample_rate=rate, preset="rules", f0_backend="crepe", crepe_model="tiny",
        device="auto", twelve_tet=True, estimate_tuning=True, pitch_reference="tuned",
        fragment_max_duration_s=0.16, fragment_dominance_ratio=2.0,
    )
    d.update(kw)
    return TranscriptionConfig(**d)


VARIANTS = {
    "V0_current": {},
    "p_self=0.990": {"p_self": 0.990},
    "p_self=0.992": {"p_self": 0.992},
    "p_self=0.994": {"p_self": 0.994},
    "merge=0.08": {"merge_same_pitch_gap_s": 0.08},
    "merge=0.10": {"merge_same_pitch_gap_s": 0.10},
    "merge=0.12": {"merge_same_pitch_gap_s": 0.12},
    "p0.992+merge0.10": {"p_self": 0.992, "merge_same_pitch_gap_s": 0.10},
    "min_dur=0.08": {"min_note_duration_s": 0.08},
}


def load(path):
    data = Path(path).read_bytes()
    samples, rate = decode(data)
    return np.asarray(samples, dtype=np.float32), rate


def transcribe(audio, rate, kw):
    res = transcribe_audio(audio, base_config(rate, **kw))
    notes = []
    for n in res.notes:
        if n.pitch is None:
            continue
        dur = float(n.offset) - float(n.onset)
        if dur <= 0:
            continue
        notes.append((int(round(float(n.pitch))), dur))
    return notes


def synth_match(got, want):
    # 允许整体八度移调（合成音为 60=do，理论应一致）
    best = None
    for shift in (-12, 0, 12):
        ok = sum(1 for i in range(min(len(got), len(want))) if got[i] == want[i] + shift)
        if best is None or ok > best[0]:
            best = (ok, shift)
    n = len(want)
    return best[0], n, len(got)


def split_metric(notes, max_dur=0.18):
    """统计短音里疑似'同音拆两半'的数量：短音且与相邻音同音/差半音。"""
    s0 = s1 = 0
    for i, (p, d) in enumerate(notes):
        if d >= max_dur:
            continue
        nbr = []
        if i > 0:
            nbr.append(notes[i-1][0])
        if i < len(notes)-1:
            nbr.append(notes[i+1][0])
        if any(abs(p - q) == 0 for q in nbr):
            s0 += 1
        elif any(abs(p - q) == 1 for q in nbr):
            s1 += 1
    return s0, s1


def main():
    rows = []
    # 预加载
    print("loading...")
    synth_audios = {k: load(SAMPLE / k) for k in SYNTH}
    fast_audio = load(SAMPLE / FAST)
    real_audios = {k: load(v) for k, v in REAL.items()}

    for vname, kw in VARIANTS.items():
        row = {"variant": vname}
        # 合成护栏
        total_ok = total_n = 0
        for k, want in SYNTH.items():
            got = [p for p, _ in transcribe(*synth_audios[k], kw)]
            ok, n, m = synth_match(got, want)
            total_ok += ok
            total_n += n
            if ok != n:
                row.setdefault("synth_fail", []).append(f"{k}:{ok}/{n}(got{m})")
        row["synth"] = f"{total_ok}/{total_n}"
        # 快速短音
        fast_notes = transcribe(*fast_audio, kw)
        row["fast_count"] = len(fast_notes)
        # 真人素材
        for rk in REAL:
            rn = transcribe(*real_audios[rk], kw)
            s0, s1 = split_metric(rn)
            row[f"{rk}_notes"] = len(rn)
            row[f"{rk}_same"] = s0
            row[f"{rk}_off1"] = s1
        rows.append(row)
        print(f"[{vname}] synth={row['synth']} fast={row['fast_count']} "
              + " ".join(f"{k}={row[f'{k}_notes']}n/{row[f'{k}_same']}s/{row[f'{k}_off1']}d" for k in REAL))

    out = Path(r"D:\Develop software\Pycharm-Projects\py_project01\first-snow-music-v2\切分实验_结果.md")
    lines = ["# 切分参数网格实验", "", "baseline：V0 当前配置（fragment0.16/dominance2.0）", ""]
    header = ["variant", "synth", "fast_count"] + sum([[f"{k}_notes", f"{k}_same", f"{k}_off1"] for k in REAL], [])
    lines.append("| " + " | ".join(header) + " |")
    lines.append("|" + "---|" * len(header))
    for r in rows:
        cells = [r["variant"], r["synth"], str(r["fast_count"])]
        for k in REAL:
            cells += [str(r[f"{k}_notes"]), str(r[f"{k}_same"]), str(r[f"{k}_off1"])]
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("synth_fail 明细：")
    for r in rows:
        if r.get("synth_fail"):
            lines.append(f"- {r['variant']}: {r['synth_fail']}")
    out.write_text("\n".join(lines), encoding="utf-8")
    print("saved ->", out)

if __name__ == "__main__":
    main()
