"""开发要求：路由负责参数与容量检查、任务调度和响应序列化，耗时操作交给 tasks。

成功响应由函数返回类型和状态码约束。业务错误抛 HTTPException，响应为
{"detail": "原因"}。请求参数校验错误返回 HTTP 422 和 detail 数组。
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from time import time
from uuid import UUID

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse

from music_engine.preprocessing import AudioInputError, decode

from .auth import AuthError, AuthUnavailable, exchange_wechat_code, resolve_openid
from .config import MAX_BYTES, Settings
from .models import GenerationRequest, HealthResponse, LoginRequest, LoginResponse, Task, UploadResponse
from .store import QuotaError, Store
from .tasks import render_task


def create_app(store: Store | None = None, settings: Settings | None = None, exchange_code=None) -> FastAPI:
    settings = settings or Settings.from_env()
    if store is None:
        store = Store(
            settings.db_path,
            settings.data_dir,
            ttl_seconds=settings.ttl_seconds,
            session_ttl_seconds=settings.session_ttl_seconds,
            max_uploads=settings.max_uploads_per_user,
            max_tasks=settings.max_tasks_per_user,
        )
    exchange = exchange_code or exchange_wechat_code

    async def clean_expired() -> None:
        while True:
            await asyncio.sleep(60)
            store.purge()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        store.recover_interrupted()
        store.purge()
        cleaner = asyncio.create_task(clean_expired())
        try:
            yield
        finally:
            cleaner.cancel()
            with suppress(asyncio.CancelledError):
                await cleaner

    app = FastAPI(title="初雪音乐 · 接口联调", lifespan=lifespan)
    app.state.store = store
    app.state.settings = settings
    app.state.exchange_code = exchange

    async def current_user(request: Request, authorization: str | None = Header(default=None)) -> str:
        state = request.app.state
        if authorization:
            scheme, _, token = authorization.partition(" ")
            if scheme.lower() != "bearer" or not token:
                raise HTTPException(401, "登录已过期，请重新登录")
            user_id = state.store.verify_token(token)
            if not user_id:
                raise HTTPException(401, "登录已过期，请重新登录")
            return user_id
        if state.settings.auth_mode == "local":
            return state.store.get_or_create_user("local:demo")
        raise HTTPException(401, "请先登录")

    @app.get("/api/health")
    async def health() -> HealthResponse:
        return HealthResponse()

    @app.post("/api/login", response_model=LoginResponse)
    async def login(payload: LoginRequest, request: Request) -> LoginResponse:
        state = request.app.state
        if not payload.code.strip():
            raise HTTPException(422, "登录 code 不能为空")
        try:
            openid = await resolve_openid(payload.code.strip(), state.settings, state.exchange_code)
        except AuthError as exc:
            raise HTTPException(401, str(exc)) from exc
        except AuthUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        user_id = state.store.get_or_create_user(openid)
        token, expires_at = state.store.create_session(user_id)
        return LoginResponse(token=token, user_id=UUID(user_id), expires_at=expires_at)

    @app.post("/api/audio/upload", status_code=201)
    async def upload(file: UploadFile, user_id: str = Depends(current_user)) -> UploadResponse:
        store.purge()
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in {".wav", ".mp3", ".m4a"}:
            raise HTTPException(415, "请选择 WAV、MP3 或 M4A 文件")
        content = await file.read(MAX_BYTES + 1)
        if not content or len(content) > MAX_BYTES:
            raise HTTPException(400, "文件为空或超过 10 MB")
        if store.count_uploads(user_id) >= settings.max_uploads_per_user:
            raise HTTPException(429, "录音已达 20 条，请等待过期")
        try:
            await asyncio.to_thread(decode, content)
        except AudioInputError as exc:
            raise HTTPException(400, str(exc)) from exc
        except FileNotFoundError as exc:
            logging.exception("服务器缺少 FFmpeg")
            raise HTTPException(503, "服务器缺少 FFmpeg") from exc
        except Exception:
            logging.exception("录音解码失败")
            raise HTTPException(500, "录音解码失败，请重新选择文件") from None
        try:
            upload_record = store.create_upload(user_id, content, suffix, file.content_type or "")
        except QuotaError as exc:
            raise HTTPException(429, str(exc)) from exc
        return UploadResponse(audio_id=upload_record.id)

    @app.post("/api/music/generate", status_code=202)
    async def create_task(request: GenerationRequest, background: BackgroundTasks, user_id: str = Depends(current_user)) -> Task:
        store.purge()
        audio = b""
        if request.audio_id is not None:
            upload = store.get_upload(user_id, request.audio_id)
            if not upload:
                raise HTTPException(404, "录音已过期，请重新上传")
            try:
                audio = upload.path.read_bytes()
            except FileNotFoundError:
                raise HTTPException(404, "录音已过期，请重新上传") from None
        try:
            task = store.add_task(user_id, request.audio_id, request.style)
        except QuotaError as exc:
            raise HTTPException(429, str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        background.add_task(render_task, store, task.id, user_id, task.style, audio, settings)
        return task

    @app.get("/api/music/list")
    async def list_music(user_id: str = Depends(current_user)) -> list[Task]:
        store.purge()
        return store.list_tasks(user_id)

    @app.get("/api/tasks/{task_id}")
    @app.get("/api/music/{task_id}")
    async def get_task(task_id: UUID, user_id: str = Depends(current_user)) -> Task:
        store.purge()
        task = store.get_task(user_id, task_id)
        if not task:
            raise HTTPException(404, "作品已删除或过期")
        return task

    @app.get(
        "/api/music/{task_id}/download",
        responses={200: {"content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}}}},
    )
    async def download(task_id: UUID, user_id: str = Depends(current_user)) -> FileResponse:
        store.purge()
        task = store.get_task(user_id, task_id)
        if not task:
            raise HTTPException(404, "作品已删除或过期")
        if task.status != "succeeded":
            raise HTTPException(409, "作品尚未生成成功")
        path = store.result_path(user_id, task_id)
        if not path or not path.exists():
            raise HTTPException(404, "作品文件不存在")
        return FileResponse(path, media_type="audio/wav", filename="{}.wav".format(task_id))

    @app.delete("/api/music/{task_id}", status_code=204)
    async def delete_music(task_id: UUID, user_id: str = Depends(current_user)) -> Response:
        store.purge()
        outcome = store.delete_task(user_id, task_id)
        if outcome == "forbidden":
            raise HTTPException(404, "作品已删除或过期")
        return Response(status_code=204)

    return app


def __getattr__(name: str):
    if name == "app":
        return create_app()
    raise AttributeError(name)
