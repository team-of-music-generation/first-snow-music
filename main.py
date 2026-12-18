"""初雪音乐统一入口。开发要求和返回约定见各函数及 docs/api.md。

运行 python main.py 启动服务。运行 python main.py check 在独立临时存储中走完九个接口。
入口只负责调度和退出码，计算、存储、业务校验分别由引擎和后台负责。
"""
import argparse
import io
import json
import sys
import tempfile
import wave
from pathlib import Path

from backend.config import MAX_BYTES, Settings
from backend.main import create_app
from backend.models import HealthResponse, LoginResponse, Task, UploadResponse
from backend.store import Store
from music_engine.synthesis import Note, synthesize


def check(source: Path | None, output: Path) -> dict[str, str | int]:
    """用独立临时存储的 FastAPI 客户端检查完整流程，返回可序列化的运行摘要。

    source 为空时生成 6 秒测试音。成功写入 WAV 后返回 status、style、
    sample_rate、frames、output 和 endpoints。失败抛出异常并清理本次任务。
    """
    from fastapi.testclient import TestClient

    if source is None:
        name = "sample.wav"
        audio = synthesize([Note(pitch, 1.0) for pitch in (60, 64, 67, 69, 67, 64)])
    else:
        if source.resolve() == output.resolve():
            raise ValueError("输出路径与输入文件相同")
        name = source.name
        with source.open("rb") as stream:
            audio = stream.read(MAX_BYTES + 1)
    if output.suffix.lower() != ".wav":
        raise ValueError("输出文件须为 .wav")
    if output.exists():
        raise FileExistsError(f"{output} 已存在，请另选 --output 路径")

    with tempfile.TemporaryDirectory() as directory:
        settings = Settings(auth_mode="local", data_dir=Path(directory))
        store = Store(settings.db_path, settings.data_dir)
        test_app = create_app(store, settings)
        with TestClient(test_app) as client:
            health = client.get("/api/health").raise_for_status()
            HealthResponse.model_validate(health.json())

            login = client.post("/api/login", json={"code": "check"})
            login_body = LoginResponse.model_validate(login.raise_for_status().json())
            headers = {"Authorization": "Bearer " + login_body.token}

            response = client.post("/api/audio/upload", files={"file": (name, audio)}, headers=headers)
            upload = UploadResponse.model_validate(response.raise_for_status().json())
            response = client.post(
                "/api/music/generate",
                json={"audio_id": str(upload.audio_id), "style": "baseline"},
                headers=headers,
            )
            accepted = Task.model_validate(response.raise_for_status().json())
            resource = f"/api/music/{accepted.id}"
            try:
                response = client.get(f"/api/tasks/{accepted.id}", headers=headers).raise_for_status()
                task = Task.model_validate(response.json())
                if task.status != "succeeded" or not task.result_url:
                    raise RuntimeError(task.error or f"任务未完成，状态为 {task.status}")
                listing = client.get("/api/music/list", headers=headers).raise_for_status().json()
                detail = client.get(resource, headers=headers).raise_for_status().json()
                if task.id != accepted.id or Task.model_validate(detail) != task or detail not in listing:
                    raise ValueError("任务、详情与作品列表不一致")
                download = client.get(task.result_url, headers=headers).raise_for_status()
                with wave.open(io.BytesIO(download.content)) as wav:
                    rate, frames = wav.getframerate(), wav.getnframes()
                    if (wav.getnchannels(), wav.getsampwidth(), rate, frames) != (1, 2, 16000, 480000):
                        raise ValueError("成品应为 30 秒、16 kHz、单声道、16 位 WAV")
                    if len(wav.readframes(frames)) != 2 * frames:
                        raise ValueError("成品音频数据不完整")
            finally:
                deleted = client.delete(resource, headers=headers).raise_for_status()
                if deleted.status_code != 204 or deleted.content:
                    raise ValueError("删除接口应返回空响应 204")
        store.close()

    with output.open("xb") as stream:
        stream.write(download.content)
    return {
        "status": task.status, "style": task.style, "sample_rate": rate,
        "frames": frames, "output": str(output), "endpoints": 9,
    }


def main(argv: list[str] | None = None) -> int:
    """解析命令并调度。正常退出返回 0，联调失败返回 1，参数错误由 argparse 退出 2。"""
    parser = argparse.ArgumentParser(description="初雪音乐服务与接口联调")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="在 127.0.0.1:8000 启动 FastAPI")
    verify = commands.add_parser("check", help="使用独立临时存储检查九个接口并导出 WAV")
    verify.add_argument("--input", type=Path, help="5–15 秒单人 WAV 或 MP3，省略时使用测试音")
    verify.add_argument("--output", type=Path, default=Path("preview.wav"), help="新 WAV 文件路径")
    args = parser.parse_args(argv)
    if args.command == "check":
        try:
            summary = check(args.input, args.output)
        except Exception as exc:
            print(f"联调失败，{exc}", file=sys.stderr)
            return 1
        print(json.dumps(summary, ensure_ascii=False))
    else:
        import uvicorn
        from backend.main import app

        uvicorn.run(app, host="127.0.0.1", port=8000, workers=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
