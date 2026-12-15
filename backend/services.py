"""开发要求：按 UUID 管理录音、任务和成品，过期后清理，所有写入由事件循环执行。

uploads 值为 Upload，tasks 值为 Task，results 值为 WAV bytes。仅供单进程联调。
"""
from dataclasses import dataclass
from time import time
from uuid import UUID, uuid4

from .models import Style, Task

TTL = 24 * 60 * 60
MAX_BYTES = 10 * 1024 * 1024


@dataclass
class Upload:
    """content 为原文件字节，expires_at 为过期的 Unix 秒数。"""
    content: bytes
    expires_at: int


class DemoStore:
    def __init__(self) -> None:
        self.uploads: dict[UUID, Upload] = {}
        self.tasks: dict[UUID, Task] = {}
        self.results: dict[UUID, bytes] = {}

    def purge(self) -> None:
        """原地删除已过期的录音与任务，返回 None。"""
        now = time()
        for key, upload in list(self.uploads.items()):
            if upload.expires_at <= now:
                del self.uploads[key]
        for key, task in list(self.tasks.items()):
            if task.expires_at <= now:
                self.delete(key)

    def delete(self, task_id: UUID) -> None:
        """按任务 UUID 幂等删除成品和任务，返回 None。"""
        self.results.pop(task_id, None)
        self.tasks.pop(task_id, None)

    def add_task(self, style: Style) -> Task:
        """返回新 Task，初始为 queued，result_url 和 error 均为 None。"""
        now = int(time())
        task = Task(id=uuid4(), style=style, created_at=now, expires_at=now + TTL)
        self.tasks[task.id] = task
        return task
