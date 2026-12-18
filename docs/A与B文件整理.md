# A 与 B 的文件整理

本文件按交付来源整理当前最终仓库（分支 `b/integrate-ac`）中的 A、B 文件；C 的接入改动单独见 [C 接入改动说明](C改动说明.md)。

## 目录归属总览

| 路径 | 归属 | 说明 |
|---|---|---|
| `miniprogram/`、`project.config.json` | A | 微信小程序页面、API 封装、播放器和 AppID；B 集成时按新接口做了适配。 |
| `backend/`、`main.py`、`deploy/`、`tests/test_demo.py`、`tests/test_tasks.py`、`tests/test_store.py` | B | 业务后端、多人登录与隔离、持久化、上传校验、部署和 B 侧测试。 |
| `music_engine/`、`scripts/`、`models/`、`tests/test_generation*.py`、`tests/test_pitch_correction.py`、`tests/test_transcription_*.py`、`tests/test_contracts.py`、`交付说明.md`、`验证记录.md`、`docs/风格开放说明.md`、`experiments/`、`analyze_humming.py`、`run_demo.py` | C | 音乐引擎、模型、引擎测试和实验资料；引擎代码按 C 交付原样合入。 |
| `README.md`、`RUNNING.md`、`HANDOVER.md`、`docs/api.md`、`.env.example`、`.gitignore`、`deploy/Dockerfile` | 集成文档/配置 | 由 B 整理并对齐 A/C 交付内容。 |

## A · 微信小程序

A 的原始交付包含 `miniprogram/` 与 `project.config.json`。最终仓库保留了 A 的页面结构、视觉样式、录音/选文件、原音对比、导出分享和 `utils/player.js`，并将接口层与页面脚本按 B 的 9 接口契约接入。A 自己的原 README 仍写旧 8 接口，没有并入最终仓库；运行方式以根 `README.md`、`RUNNING.md` 和 `docs/api.md` 为准。A 原交付到最终仓库的逐行差异见 [A代码改动.diff](A代码改动.diff)。

### 集成时改动过的 A 文件

| 文件 | 集成改动 |
|---|---|
| `miniprogram/services/api.js` | 改为 9 个接口；加入 `wx.login`、`/api/login`、Bearer 头、401 重登、本地 `local-debug` 登录兜底。 |
| `miniprogram/app.js` | 只保留 `apiBase`，移除旧的演示身份配置。 |
| `miniprogram/pages/create/create.js` | 示例旋律可不带录音；按录音续写先上传再生成；接入风格选择、`running` 状态、轮询超时和复用 `audio_id`。 |
| `miniprogram/pages/create/create.wxml` | 增加续写风格选择器、风格/状态展示和任务错误提示。 |
| `miniprogram/pages/create/create.wxss` | 增加风格选择器样式。 |
| `miniprogram/pages/works/works.js` | 适配返回的 Task 数组、`running` 状态、风格中文名和创建时间。 |
| `miniprogram/pages/works/works.wxml` | 展示整理后的风格与创建时间。 |
| `miniprogram/pages/profile/profile.js` | 展示登录状态，读取当前用户 ID。 |
| `miniprogram/pages/profile/profile.wxml` | 将旧的单人内存说明改为账号隔离、24 小时保留和当前登录状态。 |
| `project.config.json` | 保留 A 的 AppID `wx9b537a93503ffc93`，只改为集成版项目描述。 |

### A 原样保留的文件

`miniprogram/app.json`、`miniprogram/app.wxss`、`miniprogram/sitemap.json`、各页面的 `.json` 文件、`works.wxss`、`profile.wxss`、`utils/player.js` 保持 A 交付原样。

> 说明：集成后 A 的页面级交互未在微信开发者工具里实际点验；`services/api.js` 的登录、重试、上传/下载和创作页提交流程用模拟 `wx` 环境的 Node 脚本验证过。

## B · 业务后端

B 的代码负责 9 个 HTTP 接口、微信登录/用户隔离、SQLite 持久化、上传校验、任务队列与部署。A/C 文件不放进 B 代码目录；B 只通过接口和依赖清单与它们衔接。

| 文件 | 状态（相对 `main`） | 职责 |
|---|---|---|
| `backend/auth.py` | 新增 | wechat/local 登录、code 换 openid、Token 生成与过期。 |
| `backend/config.py` | 新增 | 环境变量、数据目录、配额、TTL、任务超时/重试等配置。 |
| `backend/main.py` | 修改 | FastAPI 路由、鉴权依赖、上传校验、M4A、demo 可选录音、隔离与下载。 |
| `backend/models.py` | 修改 | `Style` 放开 baseline/calm/bright；demo 可不带 `audio_id`。 |
| `backend/store.py` | 新增 | SQLite + 本地文件、用户隔离、配额、TTL；旧库 `audio_id NOT NULL` 自动迁移。 |
| `backend/services.py` | 修改 | 兼容导出容量常量和持久化 Store。 |
| `backend/tasks.py` | 修改 | 工作线程生成、超时、非超时重试、重启中断处理。 |
| `backend/requirements.txt` | 修改 | 服务依赖并加入 transcPybe/CREPE、MIDI-GPT 依赖。 |
| `main.py` | 修改 | 启动与 `check` 联调；`check` 走完 9 个接口并输出摘要。 |
| `tests/test_demo.py` | 修改/扩展 | 上传校验、隔离、持久化、demo 无录音、新风格和 M4A 上传。 |
| `tests/test_tasks.py` | 新增 | 超时、重试、重启中断。 |
| `tests/test_store.py` | 新增 | 旧任务表 schema 迁移测试。 |
| `.env.example` | 新增 | 鉴权、数据目录、TTL、配额、模型及音准校正配置模板。 |
| `deploy/Dockerfile` | 修改 | 安装 FFmpeg/libgomp1、端口、数据和模型卷。 |
| `deploy/first-snow-music.service` | 新增 | 服务器 systemd 服务单元。 |
| `.gitignore` | 修改 | 排除 `models/`、`data/`、模型分片和 demo 输出。 |

`tests/test_contracts.py` 同时含 B 接口联调与 C 的引擎契约测试（例如 M4A 解码）；`tests/test_generation*.py`、`test_pitch_correction.py`、`test_transcription_*.py` 属于 C。

## 文档入口

- `README.md`：项目运行、目录索引和开发顺序。
- `RUNNING.md`：新环境安装、模型、测试、微信工具和 Docker。
- `docs/api.md`：9 个接口、登录、风格和错误处理。
- `HANDOVER.md`：整体交接和 sm 需要知道的状态。
- `docs/C改动说明.md`：C 接入改动的独立整理（C 引擎自身未改）。
