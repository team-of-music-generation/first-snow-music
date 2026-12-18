# 初雪音乐 · 联调接口约定

Ubuntu 24.04 LTS 服务器上的默认接口地址为 `http://127.0.0.1:8000/api`。路径表省略 `/api`。按 [README 的联调步骤](../README.md#3-连接微信开发者工具) 建立 SSH 隧道后，开发电脑可通过 [交互文档](http://127.0.0.1:8000/docs) 逐个调用接口。

## 主入口和调用顺序

[main.py](../main.py) 的 `main(argv=None) -> int` 负责命令行调度。默认或传入 `serve` 启动服务。传入 `check` 时调用 `check(source, output)`，成功返回字典并输出 JSON，进程退出码为 0。联调失败时将错误写入标准错误并返回 1，参数错误时 argparse 退出码为 2。输入和输出路径均相对于运行命令的目录。

```mermaid
flowchart TD
    A["main()"] -->|serve| B["Uvicorn 启动服务"]
    A -->|check| C["进程内客户端依次请求九个接口"]
    B --> D["backend/main.py · HTTP 路由"]
    C --> D
    D --> E["store.py · SQLite + 文件存储"]
    D --> F["tasks.py · render_task"]
    F --> G["pipeline.py · generate"]
    G -->|baseline| H["decode → transcribe → extend"]
    H --> I["synthesize"]
    G -->|demo| I
    I --> J["写入 WAV 并更新任务状态"]
    J --> K["客户端查询并下载"]
```

微信页面调用 `miniprogram/services/api.js`，通过网络访问同一组路由。服务启动时等待请求。仅 `check` 自动执行下面的全套操作，删除范围限于本次测试任务。

## 请求顺序

| 方法与路径 | 请求 | 成功响应 |
|---|---|---|
| POST /login | JSON {"code":"..."} | 200，返回 token、user_id、expires_at |
| GET /health | 无 | 200，返回当前模式 demo |
| POST /audio/upload | multipart/form-data，字段 file | 201，返回 audio_id |
| POST /music/generate | JSON，audio_id 必填，style 默认为 demo | 202，返回任务对象 |
| GET /tasks/{id} | 任务 UUID | 200，返回任务对象 |
| GET /music/list | 无 | 200，按创建顺序倒序的任务数组，空列表为 [] |
| GET /music/{id} | 同一任务 UUID | 200，返回任务详情 |
| GET /music/{id}/download | 任务成功后调用 | 200，audio/wav 二进制内容 |
| DELETE /music/{id} | 同一任务 UUID | 204，空响应。重复删除也返回 204 |

除 /health 和 /login 外均需 Authorization: Bearer <token>。SNOW_AUTH_MODE=local 时旧客户端无 Token 会落到本地 demo 用户；生产设置 wechat 后必须登录。录音和任务按用户隔离，每用户最多 20 条录音、50 个任务。单条录音最大 10 MB；上传阶段就做服务端解码、5–15 秒时长和静音检查，失败不返回 201。创建任务时 style 可选 demo 或 baseline。MP3 允许尾部最多 0.1 秒的编码填充，超过 15 秒的填充会裁掉。

## 各文件开发要求与返回值

| 模块与调用 | 返回类型 | 交付约定 |
|---|---|---|
| `backend/main.py` 中的 health、upload | HealthResponse、UploadResponse | JSON 分别为 `{"mode":"demo"}`、`{"audio_id":"<UUID>"}` |
| `backend/models.py` 中的 GenerationRequest、Task | Pydantic 模型 | 入参验证 UUID 和模式，出参检查状态与下载地址、错误是否一致 |
| backend/store.py 中的 Store | Task/Upload | SQLite + 本地文件存储；按 user_id 隔离，TTL 清理，重启后已成功任务保留 |
| backend/tasks.py 中的 render_task(store, task_id, user_id, style, audio, settings) | await 后为 None | 在工作线程生成；超时/失败写回 failed；删除后禁止回写 |
| `music_engine/pipeline.py` 中的 generate(audio, style) | bytes | 完整的 30 秒 WAV，发生错误停止后续处理 |
| `preprocessing.py` 中的 decode(audio) | tuple[list[float], int] | 单声道浮点采样点在 [-1, 1] 内，采样率 16000 Hz |
| `transcription.py` 中的 transcribe(samples, sample_rate) | list[Note] | 按时间顺序输出单声部，合并连续同音，保留休止，时长之和等于原音 |
| `generation.py` 中的 extend(theme, style, target_seconds) | list[Note] | 返回原主题加续写部分，总时长为目标秒数。保留输入列表 |
| `synthesis.py` 中的 synthesize(notes, rate=16000) | bytes | 单声道 PCM16 WAV 文件，含文件头，默认 30 秒成品有 480000 帧 |

音符在 Python 内部按 `Note(pitch=69, seconds=0.5)` 表示。pitch 为 MIDI 整数 0–127，None 表示休止。seconds 必须是有限正数。解码或音高识别失败抛出 `AudioInputError`，任务层把可展示的原因写入 error。未预期的内部异常只向客户端提供通用提示。

### 微信端 Promise 约定

| services/api.js 方法 | 成功时的值 |
|---|---|
| health() | 含 mode 的对象 |
| upload(filePath) | 含 audio_id 的对象 |
| generate(audioId, style)、task(id)、detail(id) | 单个 Task 对象 |
| works() | Task 数组 |
| download(id) | 微信临时文件路径字符串，可交给播放器 |
| remove(id) | null，对应 HTTP 204 |

网络或 HTTP 失败时 Promise 以 Error 拒绝。查询已失败的任务时 HTTP 仍为 200，页面读取 status 与 error。

### 提交示例

先上传文件，将返回的 audio_id 放入生成请求。重新生成时可以沿用同一条录音，每次提交会创建独立任务。

```json
{
  "audio_id": "90ecbf1a-1f01-4943-8ad3-efba0a640491",
  "style": "baseline"
}
```

### 查询成功示例

```json
{
  "id": "877d1e92-5ed8-43ca-a20f-4d19719cc431",
  "status": "succeeded",
  "style": "baseline",
  "created_at": 1797292800,
  "expires_at": 1797379200,
  "result_url": "/api/music/877d1e92-5ed8-43ca-a20f-4d19719cc431/download",
  "error": null
}
```

时间字段是 Unix 秒。result_url 相对于服务根地址。返回成功前 result_url 为 null。任务从 queued 进入 running，随后进入 succeeded 或 failed。失败时 error 提供可显示的原因。前端默认间隔 1.2 秒查询，单轮最多等待约 2 分钟，切回创作页可恢复查询。

### 查询失败示例

以同一个任务的失败情形为例，原音为静音时，响应结构如下。

```json
{
  "id": "877d1e92-5ed8-43ca-a20f-4d19719cc431",
  "status": "failed",
  "style": "baseline",
  "created_at": 1797292800,
  "expires_at": 1797379200,
  "result_url": null,
  "error": "未检测到有效声音，请靠近麦克风重录"
}
```

### 常见异常

HTTP 业务错误返回 `{"detail":"原因"}`。参数错误返回 `{"detail":[{"loc":["body","style"],"msg":"...","type":"..."}]}`，校验项还可能带有其他字段。

| HTTP 状态 | 情况 | 客户端处理 |
|---|---|---|
| 400、415 | 空文件、文件过大、扩展名不支持 | 重新选择文件 |
| 401 | 未登录（wechat 模式）、Token 无效或已过期 | 重新调用 /login |
| 404 | 录音或任务不存在、已过期或不属于当前用户 | 重新上传或刷新列表 |
| 409 | 下载时任务尚未成功 | 检查任务状态 |
| 422 | UUID、参数或风格无效 | 按接口定义修正输入 |
| 429 | 超过每用户配额（20 条录音 / 50 个任务） | 删除旧记录或等待过期 |

录音和任务分别从各自的创建时间起计算 24 小时。删除任务会清除任务和成品，原录音保留到过期，供再生成使用。数据持久化在 ./data；服务重启后成功任务保留，未完成任务标记为失败。


## 多人版本（B 后端）补充

### 登录

POST /api/login 请求 {"code":"wx.login 返回的 code"}。wechat 模式用它换取 openid；local 模式接受任意非空 code，便于本地联调。成功返回：

    {"token":"<opaque token>","user_id":"<UUID>","expires_at":<Unix 秒>}

除 /api/health、/api/login 外都在请求头带 Authorization: Bearer <token>。Token 只存 SHA-256；会话默认 7 天。local 模式无 Token 时落到固定的 local:demo 用户，带无效/过期 Token 仍返回 401。

### 上传与任务

- 上传阶段调用 music_engine.preprocessing.decode，拒绝不可解码、超出 5–15 秒或静音的音频（400）；缺少 FFmpeg 返回 503。
- 任务状态持久化为 queued -> running -> succeeded/failed。SNOW_TASK_TIMEOUT_SECONDS（默认 90 秒）超时标记失败；超时线程无法终止，因此不自动重试。非超时异常按 SNOW_TASK_MAX_RETRIES（默认 1）重试。
- 访问他人上传/任务均返回 404；删除自己的任务 204 且幂等，删除他人任务 404 且不删除。
- 服务重启后已成功任务和录音保留；queued/running 任务标记失败，提示“服务重启，请重新生成”。

### 持久化与配置

数据默认放在 ./data（music.db、uploads/、results/）。环境变量见仓库 .env.example：

- SNOW_AUTH_MODE=local|wechat
- WECHAT_APPID、WECHAT_SECRET（wechat 模式必填）
- SNOW_DATA_DIR、TTL、会话 TTL、每用户配额、任务超时/重试

### A 客户端对接

1. wx.login 后 POST /api/login，保存 token。
2. wx.request、wx.uploadFile、wx.downloadFile 加 Authorization: Bearer <token>；401 时重登一次。
3. 真机部署时把 apiBase 指向 https://<域名>/api，并在微信公众平台配置合法域名。
