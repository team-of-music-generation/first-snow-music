"""开发要求：在此统一 HTTP 字段，变更时同步 docs/api.md 和小程序 services/api.js。

JSON 中 UUID 为连字符字符串，时间为整数 Unix 秒，空值为 null。
请求校验失败按 FastAPI 约定返回 422 和 detail 数组。
"""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

Style = Literal["demo", "baseline", "calm", "bright"]


class HealthResponse(BaseModel):
    """GET /health 返回 {"mode":"demo"}，mode 表示默认模式。"""

    mode: Literal["demo"] = "demo"


class LoginRequest(BaseModel):
    """POST /login 的微信 code；local 模式接受任意非空字符串。"""

    code: str = Field(min_length=1, max_length=512)


class LoginResponse(BaseModel):
    """登录成功返回的 Token 与会话过期时间。"""

    token: str
    user_id: UUID
    expires_at: int


class UploadResponse(BaseModel):
    """上传成功返回 {"audio_id":"<UUID>"}，用于创建生成任务。"""

    audio_id: UUID


class GenerationRequest(BaseModel):
    """创建任务的请求体。demo 可不带录音；真实续写必须提供 audio_id。"""

    audio_id: UUID | None = None
    style: Style = "demo"

    @model_validator(mode="after")
    def check_audio(self) -> "GenerationRequest":
        """真实续写需要录音；demo 是固定示例，可不依赖录音。"""
        if self.style != "demo" and self.audio_id is None:
            raise ValueError("按录音续写需要先上传录音")
        return self


class Task(BaseModel):
    """创建、查询、详情共用此结构，列表返回 Task 数组。

    排队和运行中两个可空字段均为空。成功只填下载地址，失败只填错误提示。
    """

    id: UUID
    status: Literal["queued", "running", "succeeded", "failed"] = "queued"
    style: Style
    created_at: int
    expires_at: int
    result_url: str | None = None
    error: str | None = None

    @model_validator(mode="after")
    def check_result(self) -> "Task":
        """返回通过状态检查的自身。字段和状态冲突时抛出 ValueError。"""
        if self.status == "succeeded":
            if self.result_url != f"/api/music/{self.id}/download" or self.error is not None:
                raise ValueError("成功任务须有对应的下载地址且无错误")
        elif self.status == "failed":
            if not self.error or self.result_url is not None:
                raise ValueError("失败任务须有错误说明且无下载地址")
        elif self.result_url is not None or self.error is not None:
            raise ValueError("未完成任务不能带结果或错误")
        return self
