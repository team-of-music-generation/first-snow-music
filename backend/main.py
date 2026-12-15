"""开发要求：路由负责参数与容量检查、任务调度和响应序列化，耗时操作交给 tasks。

成功响应由函数返回类型和状态码约束。业务错误抛 HTTPException，响应为
{"detail": "原因"}。请求参数校验错误返回 HTTP 422 和 detail 数组。
"""
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from time import time
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, FastAPI, HTTPException, Response, UploadFile

from .models import GenerationRequest, HealthResponse, Task, UploadResponse
from .services import MAX_BYTES, TTL, DemoStore, Upload
from .tasks import render_task

store = DemoStore()


async def clean_expired() -> None:
    """每分钟清理过期对象，取消时退出，不返回业务数据。"""
    while True:
        await asyncio.sleep(60)
        store.purge()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """启动清理协程，向 FastAPI 交付一次 None，关停时取消清理。"""
    cleaner = asyncio.create_task(clean_expired())
    try:
        yield
    finally:
        cleaner.cancel()
        with suppress(asyncio.CancelledError):
            await cleaner


app = FastAPI(title="初雪音乐 · 接口联调", lifespan=lifespan)


@app.get("/api/health")
async def health() -> HealthResponse:
    """200，返回默认模式 {"mode": "demo"}。"""
    return HealthResponse()


@app.post("/api/audio/upload", status_code=201)
async def upload(file: UploadFile) -> UploadResponse:
    """接收表单 file，201 返回 {"audio_id": "<UUID>"}，供重复创建任务。"""
    store.purge()
    if Path(file.filename or "").suffix.lower() not in {".wav", ".mp3"}:
        raise HTTPException(415, "请选择 WAV 或 MP3 文件")
    content = await file.read(MAX_BYTES + 1)
    if len(store.uploads) >= 20:
        raise HTTPException(429, "演示录音已达 20 条，请等待过期")
    if not content or len(content) > MAX_BYTES:
        raise HTTPException(400, "文件为空或超过 10 MB")
    audio_id = uuid4()
    store.uploads[audio_id] = Upload(content, int(time()) + TTL)
    return UploadResponse(audio_id=audio_id)


@app.post("/api/music/generate", status_code=202)
async def create_task(request: GenerationRequest, background: BackgroundTasks) -> Task:
    """接收 audio_id 和可选 style，202 返回 queued 状态的 Task，后台异步处理。"""
    store.purge()
    upload = store.uploads.get(request.audio_id)
    if not upload:
        raise HTTPException(404, "录音已过期，请重新上传")
    if len(store.tasks) >= 50:
        raise HTTPException(429, "请先删除部分演示作品")
    task = store.add_task(request.style)
    background.add_task(render_task, store, task, upload.content)
    return task


@app.get("/api/music/list")
async def list_music() -> list[Task]:
    """200 返回按创建顺序倒序排列的 Task 数组，无作品时返回 []。"""
    store.purge()
    return list(reversed(store.tasks.values()))


@app.get("/api/tasks/{task_id}")
@app.get("/api/music/{task_id}")
async def get_task(task_id: UUID) -> Task:
    """状态与详情共用实现。200 返回单个 Task，过期或不存在返回 404。"""
    store.purge()
    task = store.tasks.get(task_id)
    if not task:
        raise HTTPException(404, "作品已删除或过期")
    return task


@app.get(
    "/api/music/{task_id}/download",
    response_class=Response,
    responses={200: {"content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}}}},
)
async def download(task_id: UUID) -> Response:
    """200 返回 audio/wav 字节流，任务未成功返回 409，任务不存在返回 404。"""
    task = await get_task(task_id)
    if task.status != "succeeded":
        raise HTTPException(409, "作品尚未生成成功")
    return Response(
        store.results[task_id],
        media_type="audio/wav",
        headers={"Content-Disposition": f'attachment; filename="{task_id}.wav"'},
    )


@app.delete("/api/music/{task_id}", status_code=204)
async def delete_music(task_id: UUID) -> Response:
    """幂等删除任务和成品，保留原音。204 空响应体。"""
    store.delete(task_id)
    return Response(status_code=204)
