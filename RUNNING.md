# 运行说明（新环境快速启动）

本目录可以独立运行，不依赖原开发机、云服务器、数据库或微信 AppID。后端默认使用 `local` 登录模式，纯本地即可跑通上传、生成、下载全流程。

- 版本：`b/multi-user-backend` @ `0f742eb`
- 入口：`main.py`
- 交接与接口：`HANDOVER.md`、`docs/api.md`

## 前置条件

- Python 3.12 推荐（语法至少要求 3.10）。
- FFmpeg 在 PATH 中，终端执行 `ffmpeg -version` 应有输出。
- 首次安装 Python 依赖需要网络。
- 仅后端联调时不需要微信开发者工具。

FFmpeg 安装方式：Windows 可用 `winget install Gyan.FFmpeg` 或官网压缩包；macOS 用 `brew install ffmpeg`；Ubuntu 用 `sudo apt install ffmpeg`。

## 1. 安装依赖并跑通

在项目根目录（能看到 `main.py` 的目录）执行。

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe main.py check --output preview.wav
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

若 `py` 不可用，把第一条命令中的 `py -3.12` 换成 `python`。

### Linux / macOS

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python main.py check --output preview.wav
.venv/bin/python -m unittest discover -s tests -v
```

预期：`check` 输出 `endpoints=9`、`frames=480000`；测试输出 `Ran 14 tests` 且全部通过。`preview.wav` 已存在时请换一个输出名。

## 2. 启动后端

```powershell
.\.venv\Scripts\python.exe main.py
```

```bash
.venv/bin/python main.py
```

保持终端运行，在另一个终端检查：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

```bash
curl -fsS http://127.0.0.1:8000/api/health
```

预期 `{"mode":"demo"}`。接口文档：<http://127.0.0.1:8000/docs>。按 Ctrl+C 停止服务。

默认配置：`SNOW_AUTH_MODE=local`、`SNOW_DATA_DIR=./data`。`local` 模式下不带 Token 的请求落到 `local:demo`，旧的联调客户端可直接使用。数据会自动创建在 `./data`。

## 3. 可选配置

需要修改模式、数据目录、会话有效期、配额、任务超时/重试时，在启动前设置环境变量；变量名见 `.env.example`。本地启动不会自动读取 `.env`，`.env` 仅由服务器的 systemd 单元读取。

示例（PowerShell）：

```powershell
$env:SNOW_AUTH_MODE = "wechat"
$env:WECHAT_APPID = "<AppID>"
$env:WECHAT_SECRET = "<Secret>"
.\.venv\Scripts\python.exe main.py
```

示例（Linux/macOS）：

```bash
SNOW_AUTH_MODE=wechat WECHAT_APPID=<AppID> WECHAT_SECRET=<Secret> .venv/bin/python main.py
```

请勿把 `.env`、AppID/Secret 或 Token 提交到仓库。

## 4. 微信小程序联调

1. 在微信开发者工具中导入项目根目录，`project.config.json` 已指向 `miniprogram/`。
2. 当前 `miniprogram/app.js` 的 `apiBase` 是 `http://127.0.0.1:8000/api`。模拟器调试时，在开发者工具中打开“不校验合法域名、HTTPS 等”选项。
3. `local` 模式下，现有客户端不带 Token 也可以联调上传、生成和列表接口。
4. 真机不能访问 `127.0.0.1`；需要把 `apiBase` 改成 HTTPS 域名，并在微信公众平台配置 request/uploadFile/downloadFile 合法域名。
5. 接入真实微信登录时，A 端需按 `HANDOVER.md` 增加 `/api/login` 调用和 `Authorization: Bearer <token>` 请求头；本包当前客户端尚未接入这一步。

## 5. 可选：Docker 启动

需要 Docker 时：

```bash
docker build -f deploy/Dockerfile -t first-snow-music .
docker volume create first-snow-data
docker run --rm -p 127.0.0.1:8000:8000 -v first-snow-data:/app/data first-snow-music
```

## 排查

- `ModuleNotFoundError`：确认使用的是 `.venv` 里的 Python，并已执行 `pip install -r backend/requirements.txt`。
- `main.py check` 报 FFmpeg 相关错误：安装 FFmpeg 后重新打开终端，确认 `ffmpeg -version` 可执行。
- `preview.wav 已存在`：删除旧文件，或用 `--output another.wav`。
- 8000 端口被占用：先停止旧服务；或执行 `.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001`（Windows 用 `.venv\Scripts\python.exe`），并同步修改客户端 `apiBase`。

更完整的服务器部署、接口和角色分工见 `README.md`、`docs/api.md`、`HANDOVER.md`。
