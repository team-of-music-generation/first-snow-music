"""耗时合成放在线程中；任务状态持久化到 Store。"""
import asyncio
import logging

from music_engine.pipeline import generate
from music_engine.preprocessing import AudioInputError
from .config import Settings
from .store import Store


async def render_task(
    store: Store,
    task_id,
    user_id: str,
    style: str,
    audio: bytes,
    settings: Settings,
) -> None:
    """queued -> running -> succeeded/failed；已删除任务不回写。"""
    if not store.mark_running(task_id, user_id):
        return
    attempt = 1
    while True:
        try:
            wav = await asyncio.wait_for(
                asyncio.to_thread(generate, audio, style),
                timeout=settings.task_timeout_seconds,
            )
            store.complete_task(task_id, user_id, wav)
            return
        except asyncio.TimeoutError:
            # to_thread 无法终止仍在运行的线程；超时后不自动重试，避免叠加生成。
            store.fail_task(task_id, user_id, "生成超时，请重新提交")
            return
        except AudioInputError as exc:
            store.fail_task(task_id, user_id, str(exc))
            return
        except FileNotFoundError as exc:
            logging.exception("缺少音频处理依赖 %s", task_id)
            message = "服务器缺少 FFmpeg" if exc.filename == "ffmpeg" else "缺少生成所需的文件"
            store.fail_task(task_id, user_id, message)
            return
        except Exception:
            logging.exception("生成失败 %s", task_id)
            if attempt > settings.task_max_retries:
                store.fail_task(task_id, user_id, "生成失败，请重新提交")
                return
            current = store.get_task(user_id, task_id)
            if current is None or current.status != "running":
                return
            store.bump_attempt(task_id, user_id)
            attempt += 1
