# -*- coding: utf-8 -*-
"""下载 MIDI-GPT 续写模型到 models/（黄牌 medium / small，可断点续传）。

用法：
    python scripts/download_models.py --model medium   # 默认
    python scripts/download_models.py --model small
    python scripts/download_models.py --model medium --token hf_xxx

需要先接受 HuggingFace 上 Metacreation/MIDI-GPT 的许可协议，并准备一个
HF Token（https://huggingface.co/settings/tokens）。也可用环境变量 HF_TOKEN 传入。

国内直连 HuggingFace 可能很慢/断流，脚本用「分块 + 多线程 + 断点续传」，
失败会自动重试；中断后重新运行会从断点继续。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import os
import threading
import time
import urllib.request

REPO = "Metacreation/MIDI-GPT"
BASE = "https://huggingface.co/" + REPO + "/resolve/main/"
MODELS = {
    "medium": ("yellow_medium-final.safetensors", 350508072),
    "small": ("yellow_small-final.safetensors", 82515744),
}
CHUNKS = 16
WORKERS = 8
LOCK = threading.Lock()


def log(msg: str) -> None:
    with LOCK:
        print(msg, flush=True)


def fetch_range(token: str, fname: str, start: int, end: int):
    req = urllib.request.Request(
        BASE + fname,
        headers={
            "Authorization": "Bearer " + token,
            "Range": "bytes=%d-%d" % (start, end),
            "User-Agent": "Mozilla/5.0",
        },
    )
    return urllib.request.urlopen(req, timeout=90)


def download_one(token: str, fname: str, expected: int, dest: str) -> None:
    size = expected
    base = size // CHUNKS
    spans = []
    for i in range(CHUNKS):
        s = i * base
        e = size - 1 if i == CHUNKS - 1 else (i + 1) * base - 1
        spans.append((i, s, e))

    def chunk_path(i: int) -> str:
        return "%s.part%02d" % (dest, i)

    def worker(i: int, s: int, e: int) -> tuple[int, int]:
        need = e - s + 1
        p = chunk_path(i)
        got = os.path.getsize(p) if os.path.exists(p) else 0
        while got < need:
            try:
                resp = fetch_range(token, fname, s + got, e)
                with open(p, "ab" if got else "wb") as f:
                    while True:
                        c = resp.read(1 << 20)
                        if not c:
                            break
                        f.write(c)
                        got += len(c)
                if got < need:
                    time.sleep(3)
            except Exception as exc:  # noqa: BLE001
                log("  chunk %02d err %s, retry" % (i, type(exc).__name__))
                time.sleep(8)
        return i, need

    log("downloading %s (%.1f MB) ..." % (fname, expected / 1048576.0))
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = [ex.submit(worker, i, s, e) for i, s, e in spans]
        for fut in concurrent.futures.as_completed(futs):
            fut.result()

    total = sum(os.path.getsize(chunk_path(i)) for i in range(CHUNKS))
    if total != expected:
        log("MISMATCH %d != %d, 请重新运行" % (total, expected))
        return
    with open(dest, "wb") as out:
        for i in range(CHUNKS):
            with open(chunk_path(i), "rb") as f:
                out.write(f.read())
    for i in range(CHUNKS):
        try:
            os.remove(chunk_path(i))
        except OSError:
            pass
    log("OK -> %s" % dest)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=list(MODELS), default="medium")
    ap.add_argument("--token", default=os.environ.get("HF_TOKEN", ""))
    ap.add_argument("--dest", default="")
    args = ap.parse_args()
    if not args.token:
        raise SystemExit("请提供 HF Token：--token hf_xxx 或设置环境变量 HF_TOKEN")
    fname, expected = MODELS[args.model]
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dest = args.dest or os.path.join(root, "models", fname)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest) and os.path.getsize(dest) == expected:
        print("已存在完整文件：%s" % dest)
        return
    download_one(args.token, fname, expected, dest)


if __name__ == "__main__":
    main()
