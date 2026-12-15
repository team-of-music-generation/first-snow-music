"""开发要求：耗时合成放在线程中，任务状态只在事件循环更新。

成功写入 WAV 后公布地址。失败只公开可读原因，禁止将内部异常详情发给客户端。
"""
import asyncio
import logging

from music_engine.pipeline import generate
from music_engine.preprocessing import AudioInputError
from .models import Task
from .services import DemoStore


async def render_task(store: DemoStore, task: Task, audio: bytes) -> None:
    """接收存储、任务和原始音频字节，返回 None。通过 Task 字段传递结果。

    状态 queued → running → succeeded 或 failed。已删除的任务禁止回写。
    """
    task.status = "running"
    try:
        wav = await asyncio.to_thread(generate, audio, task.style)
    except FileNotFoundError as exc:
        logging.exception("缺少音频处理依赖 %s", task.id)
        task.status = "failed"
        task.error = "服务器缺少 FFmpeg" if exc.filename == "ffmpeg" else "缺少生成所需的文件"
        return
    except AudioInputError as exc:
        task.status = "failed"
        task.error = str(exc)
        return
    except Exception:
        logging.exception("生成失败 %s", task.id)
        task.status = "failed"
        task.error = "生成失败，请重新提交"
        return

    store.purge()
    if task.id in store.tasks:
        store.results[task.id] = wav
        task.result_url = f"/api/music/{task.id}/download"
        task.status = "succeeded"
