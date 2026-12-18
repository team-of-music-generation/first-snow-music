# 初雪音乐 · first-snow-music

微信小程序工程。后台使用 **Python 3.12**，可本地运行，也可部署在 **Ubuntu 24.04 LTS 云服务器**；开发电脑上的微信开发者工具可通过 SSH 隧道访问服务器后台。其他环境快速运行见 [RUNNING.md](RUNNING.md)。

**从 [main.py](main.py) 开始读。** `main()` 提供两个入口。默认启动 FastAPI，传入 `check` 可在一次命令中依次检查全部 9 个 HTTP 接口，包括录音上传、生成、查询、试听文件下载和删除。各文件的函数注释和 [接口文档](docs/api.md) 列出了开发要求、输入、输出及失败处理。

- **固定示例 demo** 为默认模式，不依赖录音，便于检查页面和播放器。
- **按录音续写 baseline / calm / bright** 用 FFmpeg 解码（WAV/MP3/M4A），transcPybe（CREPE 逐帧音高 + HMM 切分）转写单音，再交给 MIDI-GPT（yellow_medium）续写到 30 秒；支持中性、舒缓、明亮三种风格，无 GPU 可在 CPU 上运行。缺少模型或依赖时自动回退规则版。

当前后端默认使用 SNOW_AUTH_MODE=local，无 Token 请求仍落到本地 demo 用户；A 小程序已在首次需要时自动 wx.login → /api/login。生产多人试用必须设置 SNOW_AUTH_MODE=wechat、WECHAT_APPID、WECHAT_SECRET 并使用 HTTPS。数据持久化到 ./data，服务重启后已成功作品保留。

## 快速启动

### 1. 在 Ubuntu 服务器准备环境

下列命令使用 Bash。假设项目目录为 `~/first-snow-music`，如果路径不同，请按实际位置修改 `cd` 命令。首次安装需要访问 Ubuntu 和 Python 软件包源。

```bash
sudo apt update
sudo apt install -y python3.12-venv curl ffmpeg
python3.12 --version
cd ~/first-snow-music
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
```

项目根目录中应有 `backend/`、`music_engine/` 和 `tests/`。所有命令直接调用虚拟环境解释器，重新打开终端后进入项目目录即可继续。

真实续写所需的 MIDI-GPT 模型不随仓库提交。把 `yellow_medium-final.safetensors`（默认）或 `yellow_small-final.safetensors` 放到 `models/`，或先到 Hugging Face 接受模型许可后执行 `.venv/bin/python scripts/download_models.py --model medium --token hf_xxx`。没有模型，或没有安装 `transcpybe` / `midigpt` 时，会自动回退规则版和 FFT，接口仍可跑通。

安装完成后可先检查完整调用流程。以下两条命令分别使用内置 6 秒测试音和你自己的 5–15 秒录音。运行第二条时请将 `humming.mp3` 替换为实际文件。每次请指定新输出文件名，防止覆盖已有作品。

```bash
.venv/bin/python main.py check --output preview.wav
.venv/bin/python main.py check --input humming.mp3 --output melody.wav
```

成功时标准输出为一行 JSON，`frames` 表示采样帧数。联调使用进程内 FastAPI 客户端，完成后删除测试任务并保存本地 WAV。服务端单独启动的实例拥有独立数据。

```json
{"status":"succeeded","style":"baseline","sample_rate":16000,"frames":480000,"output":"preview.wav","endpoints":9}
```

### 2. 启动后台并检查服务

在服务器上执行以下命令，保持该终端运行。数据保存在 `./data`，请使用单个工作进程。

```bash
cd ~/first-snow-music
.venv/bin/python main.py
```

另开一个服务器终端执行健康检查，预期响应为 `{"mode":"demo"}`。按 Ctrl+C 可停止前台服务。

```bash
curl -fsS http://127.0.0.1:8000/api/health
```

### 3. 连接微信开发者工具

在**开发电脑**的终端运行 SSH 转发命令，将 `user@example.com` 换成实际的服务器登录用户名和主机地址。保持 SSH 会话开启。后台只监听服务器的回环地址，联调时无需在云服务器安全组开放 8000 端口。

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8000:127.0.0.1:8000 user@example.com
```

1. 在开发电脑打开 [健康检查](http://127.0.0.1:8000/api/health) 和 [接口调试页](http://127.0.0.1:8000/docs)，确认请求能通过隧道到达服务器。
2. 在微信开发者工具中导入含 `project.config.json` 的项目根目录。代码根目录已配置为 `miniprogram/`。当前 `project.config.json` 使用 A 的联调 AppID `wx9b537a93503ffc93`；如果账号没有该 AppID 权限，换成自己的 AppID 或测试号。
3. 使用上述隧道时，[app.js](miniprogram/app.js) 的 `apiBase` 保留 `http://127.0.0.1:8000/api`。仅在模拟器调试本地 HTTP 时，按需在开发者工具的本地设置里跳过合法域名及 HTTPS 校验。
4. 点击「编译」。示例旋律可直接点「生成示例旋律」；按录音续写需录制 5–15 秒（或从聊天选择 WAV/MP3/M4A），再选中性/舒缓/明亮后点「续写旋律」。首次调用会自动 `wx.login` 并登录。生成后可试听、对比原音、在「我的作品」刷新或导出。

真机上的 `127.0.0.1` 指向手机自身。真机联调需使用设备可达的受控 HTTPS 地址，并将 `apiBase` 改为对应的接口前缀，例如 `https://music.example.com/api`。录音、选文件及分享能力需要在相应账号和设备上验证。

### 4. 运行接口测试

在服务器的项目目录执行。测试使用 FastAPI 的进程内客户端和独立临时存储，可在启动后台之前运行。

```bash
cd ~/first-snow-music
.venv/bin/python -m unittest discover -s tests -v
```

安装全部依赖并放好模型后，应有 49 个用例通过（已在 Python 3.12 与 3.14 验证）；缺 `transcpybe`、`midigpt` 或模型时，相关引擎测试会自动跳过。

### 5. 可选的容器启动方式

服务器已安装 Docker 时，也可以使用以下命令启动同一后台。容器与第 2 步占用同一端口，请选择一种启动方式。

```bash
cd ~/first-snow-music
docker build -f deploy/Dockerfile -t first-snow-demo .
docker run --rm -p 127.0.0.1:8000:8000 \
  -v "$(pwd)/data:/app/data" \
  -v "$(pwd)/models:/app/models:ro" \
  first-snow-demo
```

## 按职责找文件

### 根目录和联调材料

| 文件 | 职责 |
|---|---|
| [main.py](main.py) | 顶层入口，启动服务或运行接口联调，输出结果摘要 |
| [.gitattributes](.gitattributes) | Git 文本换行规范 |
| [README.md](README.md) | 运行方法、能力边界及逐文件索引 |
| [RUNNING.md](RUNNING.md) | 本地和其他环境快速运行说明 |
| [HANDOVER.md](HANDOVER.md) | 最终交接说明：A/B/C 集成结果、改动文件、测试与后续步骤 |
| [project.config.json](project.config.json) | 微信开发者工具入口、AppID 和小程序代码根目录 |
| [.gitignore](.gitignore) | 忽略虚拟环境、缓存、本机设置及环境变量文件 |
| [.dockerignore](.dockerignore) | 限制容器构建上下文，只带入后端和引擎需要的源文件 |
| [docs/api.md](docs/api.md) | 前后端接口、状态、示例请求和错误处理 |
| [docs/风格开放说明.md](docs/风格开放说明.md) | 风格开放与 A/B 接入状态 |
| [docs/A与B文件整理.md](docs/A与B文件整理.md) | A 与 B 的文件归属、集成改动和 B 后端职责 |
| [docs/C改动说明.md](docs/C改动说明.md) | C 引擎本身未改；只列接入 C 时改动的 B/A 部分 |
| [docs/A代码改动.diff](docs/A代码改动.diff) | A 交付文件到最终仓库的逐行差异 |
| [交付说明.md](交付说明.md) | C 引擎交付说明、模型下载和已知边界 |
| [验证记录.md](验证记录.md) | C 引擎实验与验证记录 |
| [scripts/download_models.py](scripts/download_models.py) | 下载 MIDI-GPT 模型到 models/ |
| [deploy/Dockerfile](deploy/Dockerfile) | 构建 Python 后台与演示引擎镜像 |
| [tests/test_contracts.py](tests/test_contracts.py) | 入口联调、音频阶段、返回格式、边界与错误测试 |
| [tests/test_demo.py](tests/test_demo.py) | 上传、任务、下载、音频格式、删除、无效输入及过期清理测试 |

### 程序员 A · 微信小程序

| 文件 | 职责 |
|---|---|
| [app.js](miniprogram/app.js) | 小程序入口与 API 基础地址 |
| [app.json](miniprogram/app.json) | 注册创作、我的作品、个人中心，设置窗口及底部导航 |
| [app.wxss](miniprogram/app.wxss) | 三个页面共用的文字、卡片与按钮样式 |
| [create.wxml](miniprogram/pages/create/create.wxml) | 创作页布局，定义录音、回放、生成、查询与导出控件 |
| [create.wxss](miniprogram/pages/create/create.wxss) | 录音按钮和录音中、禁用状态样式 |
| [create.js](miniprogram/pages/create/create.js) | 录音管理、聊天文件选择、风格选择、提交、任务恢复、轮询、对比播放与导出 |
| [works.wxml](miniprogram/pages/works/works.wxml) | 展示作品列表、状态、试听与删除操作 |
| [works.js](miniprogram/pages/works/works.js) | 刷新列表、下载试听、确认删除 |
| [profile.wxml](miniprogram/pages/profile/profile.wxml) | 显示登录状态、账号数据说明和权限入口 |
| [profile.js](miniprogram/pages/profile/profile.js) | 触发登录状态展示并打开微信小程序权限设置 |
| [services/api.js](miniprogram/services/api.js) | 封装 9 个接口、wx.login、Bearer 鉴权与 401 重登 |
| [utils/player.js](miniprogram/utils/player.js) | 管理单个音频播放器，切换时停止旧音源，退出时释放资源 |

### 程序员 B · 业务后台

| 文件 | 职责 |
|---|---|
| [backend/__init__.py](backend/__init__.py) | 声明后台 Python 包 |
| [backend/main.py](backend/main.py) | FastAPI 应用入口、路由、文件检查、定时清理和结果下载 |
| [backend/auth.py](backend/auth.py) | 微信登录、local 模式和 Token 校验 |
| [backend/config.py](backend/config.py) | 环境变量与运行参数 |
| [backend/models.py](backend/models.py) | 生成请求和任务响应的数据模型，限制允许的状态与风格 |
| [backend/services.py](backend/services.py) | 兼容导出容量常量与持久化 Store |
| [backend/store.py](backend/store.py) | SQLite + 本地文件持久化、用户隔离、配额与 TTL |
| [backend/tasks.py](backend/tasks.py) | 在线程中调用引擎，处理超时/重试、更新状态，防止已删除任务重新写回 |
| [backend/requirements.txt](backend/requirements.txt) | 服务依赖、NumPy、transcPybe、MIDI-GPT 及 HTTP 联调依赖 |

### 程序员 C · 音乐生成引擎

| 文件 | 职责 |
|---|---|
| [music_engine/__init__.py](music_engine/__init__.py) | 声明音乐引擎 Python 包 |
| [pipeline.py](music_engine/pipeline.py) | 唯一生成入口，返回 30 秒 WAV；转写优先 transcPybe，续写优先 MIDI-GPT |
| [preprocessing.py](music_engine/preprocessing.py) | FFmpeg 解码 WAV/MP3/M4A、采样率统一、长度与静音检查 |
| [transcription_transcpybe.py](music_engine/transcription_transcpybe.py) | 终版转写：transcPybe + CREPE-tiny + 切分后处理 |
| [transcription_crepe.py](music_engine/transcription_crepe.py) | CREPE + onset 转写（回退） |
| [transcription.py](music_engine/transcription.py) | FFT 音高转写（回退） |
| [generation_midigpt.py](music_engine/generation_midigpt.py) | MIDI-GPT 续写（yellow_medium / yellow_small） |
| [generation.py](music_engine/generation.py) | 规则续写（回退），支持 baseline / calm / bright |
| [pitch_correction.py](music_engine/pitch_correction.py) | 转写后的整体音准校正 |
| [synthesis.py](music_engine/synthesis.py) | 定义 Note 音符，按音高、时长和休止渲染单声道 WAV |

模型文件 `models/yellow_medium-final.safetensors`（默认）和 `models/yellow_small-final.safetensors`（备用）体积较大，已在 `.gitignore` 中排除，需单独下载或拷贝。

## 建议的开发顺序

> 第 2~4 步已由本次 A/B/C 交付覆盖；下面保留原始说明，便于了解接口和后续优化方向。

1. **看一次调用流程。** 从 `create.js → services/api.js → backend/main.py → backend/tasks.py → music_engine/pipeline.py` 追踪一次提交，返回时按任务 ID 查询和下载。
2. **验证真实音乐效果。** 保持 `decode`、`transcribe`、`extend` 的返回格式，用 10 段真实样例比较规则基线与候选模型的主题保留、新乐句、音域和节奏。
3. **开放已验证的风格。** 同步调整 `backend/models.py` 的允许值、客户端请求和创作页。保证示例输出和真实生成有清楚标识。
4. **准备多人试用。** 实现微信登录和资源归属校验，补齐服务端解码检查、持久化、超时重试和跨用户隔离，再部署到受控环境。


## 集成版本（A/B/C）与服务器

当前项目已集成：B 多人后端（登录、隔离、SQLite 持久化、上传校验）、A 小程序（9 接口、`wx.login`、Bearer 鉴权、风格选择与导出分享）和 C 引擎（transcPybe + MIDI-GPT，支持 baseline / calm / bright）。详细契约见 docs/api.md；环境变量模板见 .env.example。

### 本地联调

    默认 SNOW_AUTH_MODE=local、SNOW_DATA_DIR=./data，无需额外配置；
    小程序会自动登录；其他无 Token 客户端仍落到 local:demo 用户：
    .venv/bin/python main.py
    .venv/bin/python main.py check --output preview.wav

    需要改配置时，在启动前设置环境变量；.env 文件只由服务器 systemd 单元通过 EnvironmentFile 读取。

### 生产（多人）

    SNOW_AUTH_MODE=wechat
    WECHAT_APPID=<小程序 AppID>
    WECHAT_SECRET=<小程序 Secret>
    SNOW_DATA_DIR=/home/ubuntu/project/first-snow-music/data

生产必须 HTTPS。A 小程序已接入 `wx.login`、`/api/login` 和 `Authorization: Bearer`；配置真实 AppID/Secret 后设置 `SNOW_AUTH_MODE=wechat`。微信公众平台配置 request/uploadFile/downloadFile 合法域名后，把 `miniprogram/app.js` 的 `apiBase` 改为 `https://<域名>/api`。小程序直接访问 127.0.0.1 只适用于开发者工具 SSH 隧道。

### 服务器

服务器项目目录：/home/ubuntu/project/first-snow-music；虚拟环境：项目内 .venv；systemd 服务：first-snow-music.service；数据目录：./data。

若服务器要启用完整 C 引擎，需安装 `backend/requirements.txt` 中的新依赖，并把模型文件放到项目 `models/` 目录（模型不提交 Git，也可用 `SNOW_MIDIGPT_MODEL` 指定路径）。

    sudo systemctl restart first-snow-music
    sudo systemctl status first-snow-music --no-pager
    journalctl -u first-snow-music -f

默认只监听 127.0.0.1:8000；开发机通过 SSH 隧道访问。要真机多人使用，必须在 443 上加 Nginx/Caddy HTTPS 反向代理，不要把 8000 直接暴露到公网。
