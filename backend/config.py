from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

MAX_BYTES = 10 * 1024 * 1024
TTL = 24 * 60 * 60


@dataclass(frozen=True)
class Settings:
    auth_mode: str = "local"
    data_dir: Path = Path("data")
    ttl_seconds: int = TTL
    session_ttl_seconds: int = 7 * 24 * 60 * 60
    max_uploads_per_user: int = 20
    max_tasks_per_user: int = 50
    task_timeout_seconds: float = 90.0
    task_max_retries: int = 1
    wechat_appid: str = ""
    wechat_secret: str = ""

    @property
    def db_path(self) -> Path:
        return self.data_dir / "music.db"

    @classmethod
    def from_env(cls) -> "Settings":
        mode = os.getenv("SNOW_AUTH_MODE", "local").strip().lower()
        if mode not in {"local", "wechat"}:
            raise ValueError("SNOW_AUTH_MODE must be local or wechat")
        def number(name: str, default: float, cast):
            raw = os.getenv(name)
            if raw is None or str(raw).strip() == "":
                return cast(default)
            return cast(raw)
        return cls(
            auth_mode=mode,
            data_dir=Path(os.getenv("SNOW_DATA_DIR", "data")).expanduser(),
            ttl_seconds=number("SNOW_TTL_SECONDS", TTL, int),
            session_ttl_seconds=number("SNOW_SESSION_TTL_SECONDS", 7 * 24 * 60 * 60, int),
            max_uploads_per_user=number("SNOW_MAX_UPLOADS_PER_USER", 20, int),
            max_tasks_per_user=number("SNOW_MAX_TASKS_PER_USER", 50, int),
            task_timeout_seconds=number("SNOW_TASK_TIMEOUT_SECONDS", 90.0, float),
            task_max_retries=number("SNOW_TASK_MAX_RETRIES", 1, int),
            wechat_appid=os.getenv("WECHAT_APPID", "").strip(),
            wechat_secret=os.getenv("WECHAT_SECRET", "").strip(),
        )
