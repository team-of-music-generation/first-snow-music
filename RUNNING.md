# 运行说明（新环境快速启动）

本目录可以独立运行，后端默认使用 `local` 登录模式，不依赖云服务器、数据库或微信 AppID；纯本地即可跑通上传、生成、下载全流程。微信小程序页面需要在微信开发者工具中打开。

- 分支：`b/integrate-ac`
- 入口：`main.py`
- 交接与接口：`HANDOVER.md`、`docs/api.md`

## 前置条件

- Python 3.12 推荐（语法至少要求 3.10）。
- FFmpeg 在 PATH 中，终端执行 `ffmpeg -version` 应有输出。
- 首次安装 Python 依赖需要网络；C 引擎会带入 torch、transcPybe、midigpt 等较大的依赖。
- FFmpeg 安装方式：Windows 可用 `winget install Gyan.FFmpeg` 或官网压缩包；macOS 用 `brew install ffmpeg`；Ubuntu 用 `sudo apt install ffmpeg`。
- 真实续写模型约 334 MB，不随仓库提交，需放在 `models/`（见下文）。

## 1. 安装依赖

在项目根目录（能看到 `main.py` 的目录）执行。

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

若 `py` 不可用，把第一条命令中的 `py -3.12` 换成 `python`。

### Linux / macOS

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
```

## 2. 放入真实续写模型（可选，但推荐）

模型不随仓库提交。把 `yellow_medium-final.safetensors`（默认，约 334 MB）和/或 `yellow_small-final.safetensors`（备用，约 79 MB）放到项目根目录的 `models/`。

也可以先到 Hugging Face 接受模型许可，再下载：

```powershell
.\.venv\Scripts\python.exe scripts\download_models.py --model medium --token hf_xxx
```

```bash
.venv/bin/python scripts/download_models.py --model medium --token hf_xxx
```

没有模型或没有安装 `transcpybe` / `midigpt` 时，后端会自动回退到规则版续写和 FFT 转写，接口仍可正常使用，但音乐效果会下降。

## 3. 跑通后端并运行测试

```powershell
.\.venv\Scripts\python.exe main.py check --output preview.wav
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

```bash
.venv/bin/python main.py check --output preview.wav
.venv/bin/python -m unittest discover -s tests -v
```

预期：`check` 输出 `endpoints=9`、`frames=480000`；装齐依赖并放好模型后测试输出 `Ran 49 tests` 且全部通过（已在 Python 3.12 与 3.14 验证）。缺 C 依赖或模型时，部分引擎测试会自动跳过。首次运行真实引擎会加载模型，耗时会更长。`preview.wav` 已存在时请换一个输出名。

## 4. 启动后端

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

默认配置：`SNOW_AUTH_MODE=local`、`SNOW_DATA_DIR=./data`。`local` 模式下不带 Token 的请求会落到 `local:demo`，小程序首次调用会自动 `wx.login` 并登录；数据会自动创建在 `./data`。

## 5. 可选配置

需要修改模式、数据目录、会话有效期、配额、任务超时/重试、模型路径或关闭音准校正时，在启动前设置环境变量；变量名见 `.env.example`。本地启动不会自动读取 `.env`，`.env` 仅由服务器的 systemd 单元读取。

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

模型路径可用 `SNOW_MIDIGPT_MODEL` 指定；设置 `SNOW_PITCH_CORRECT=0` 可关闭音准校正。请勿把 `.env`、AppID/Secret 或 Token 提交到仓库。

## 6. 微信小程序联调

1. 在微信开发者工具中导入项目根目录，`project.config.json` 已指向 `miniprogram/`。当前使用 A 的联调 AppID `wx9b537a93503ffc93`；如果账号没有权限，换成自己的 AppID 或测试号。
2. `miniprogram/app.js` 的 `apiBase` 默认是 `http://127.0.0.1:8000/api`。模拟器调试时，在开发者工具中打开“不校验合法域名、HTTPS 等”选项。
3. 小程序已接入 `wx.login → /api/login → Authorization: Bearer`；401 会重登一次。`local` 模式下即使不带 Token 也能联调，但当前页面会主动登录；如果本地模拟器的 `wx.login` 失败且 `apiBase` 是 `127.0.0.1/localhost`，会自动用 `local-debug` code 兜底（仅 local 后端有效）。
4. 示例旋律是固定示例，不需要录音；按录音续写需要先录制或选择 WAV/MP3/M4A，时长 5–15 秒，并可选 baseline / calm / bright。
5. 真机不能访问 `127.0.0.1`；需要把 `apiBase` 改成 HTTPS 域名，并在微信公众平台配置 request/uploadFile/downloadFile 合法域名。

## 7. 可选：Docker 启动

需要 Docker 时：

```bash
docker build -f deploy/Dockerfile -t first-snow-music .
docker volume create first-snow-data
docker run --rm -p 127.0.0.1:8000:8000 -v first-snow-data:/app/data -v "$(pwd)/models:/app/models:ro" first-snow-music
```

Windows PowerShell 可将最后一个挂载路径改为 `${PWD}\models:/app/models:ro`；如果暂时没有模型，可去掉模型挂载，服务会回退规则版。

## 排查

- `ModuleNotFoundError`：确认使用的是 `.venv` 里的 Python，并已执行 `pip install -r backend/requirements.txt`。
- `main.py check` 报 FFmpeg 相关错误：安装 FFmpeg 后重新打开终端，确认 `ffmpeg -version` 可执行。
- 真实续写耗时较长或效果偏规则：确认 `models/yellow_medium-final.safetensors` 存在，且被改成了完整文件；检查是否已安装 `transcpybe` 和 `midigpt`。
- `preview.wav 已存在`：删除旧文件，或用 `--output another.wav`。
- 8000 端口被占用：先停止旧服务；或执行 `.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001`（Windows 用 `.venv\Scripts\python.exe`），并同步修改客户端 `apiBase`。

更完整的服务器部署、接口和角色分工见 `README.md`、`docs/api.md`、`HANDOVER.md`。
