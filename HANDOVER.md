# first-snow-music 交接单（B 后端）

- 日期：2026-12-17
- 读者：sm、A（小程序）、C（音乐引擎）
- 当前版本：`b/multi-user-backend` @ `0f742eb`；测试服务器已部署同一版本
- 口径：要求不变，按最新版本交接；不再改动，无需回复确认。
- 本地运行：见 `RUNNING.md`。

## 一页速览

| 项目 | 现状 |
|---|---|
| 接口 | 9 个，含 `POST /api/login`；除 `/health`、`/login` 外需 `Authorization: Bearer <token>` |
| 登录 | wechat 模式用 `wx.login` 的 code 换 openid；local 模式接受任意非空 code |
| 存储 | SQLite + 本地文件，位于 `./data`；按 `user_id` 隔离；重启后成功作品保留 |
| 上传校验 | 上传阶段调用 `decode`，非法/静音/不在 5–15 秒的音频直接返回 400 |
| 任务 | 默认 90 秒超时；超时失败且不重试；非超时异常重试 1 次；重启时未完成任务标记失败 |
| 配额 | 每用户最多 20 条录音、50 个任务；录音/任务 24 小时过期；Token 默认 7 天 |
| 验证 | 14 个 unittest 通过；`main.py check` 输出 `endpoints=9`、30 秒 WAV |
| 服务器 | 服务 active，`SNOW_AUTH_MODE=local`，仅监听 `127.0.0.1:8000` |
| 待补齐 | 真实微信登录、HTTPS、A 客户端适配、GitHub 推送 |

## 给 sm

### 当前实现

- 9 个 HTTP 接口，新增 `/api/login`，包含登录鉴权与用户隔离。
- 存储为 SQLite + 本地文件，重启后成功作品保留。
- 非法/静音/时长错误在上传阶段直接返回 400，不再进入任务失败阶段。
- 任务支持超时、异常重试、重启中断处理。

### sm 需知（无需回复）

- 当前未启用真实微信登录和 HTTPS；生产使用前仍需真实 AppID/Secret、HTTPS 域名和 A 端适配。
- 代码尚未 push 到 GitHub，目前只在本地和测试服务器。

### 服务器

- 项目目录：`/home/ubuntu/project/first-snow-music`
- 服务：`first-snow-music.service`
- 运行配置：`.env` 中 `SNOW_AUTH_MODE=local`；数据目录 `./data`
- 访问方式：仅本机 `127.0.0.1:8000`，开发机通过 SSH 隧道访问；无 HTTPS，未开放公网 8000
- 登录账号、AppID/Secret、云密钥由负责人单独提供；本文件不记录任何密码或密钥

服务器常用检查：

```bash
cd /home/ubuntu/project/first-snow-music
curl -fsS http://127.0.0.1:8000/api/health
sudo systemctl status first-snow-music --no-pager
sudo systemctl restart first-snow-music
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python main.py check --output preview.wav
```

预期：健康检查返回 `{"mode":"demo"}`；测试 14 个通过；`check` 输出 `endpoints=9`、`frames=480000`。

## 给 A（小程序）

当前 `miniprogram/` 状态：`services/api.js` 还没有登录方法，也没有请求头；`app.js` 的 `apiBase` 仍是 `http://127.0.0.1:8000/api`。

1. `wx.login` 拿到 code 后，调用 `POST /api/login`，请求体 `{"code":"<code>"}`；保存返回的 `token`、`user_id`、`expires_at`。
2. 给 `wx.request`、`wx.uploadFile`、`wx.downloadFile` 都加请求头 `Authorization: Bearer <token>`；`/health` 和 `/login` 不需要。
3. 收到 401 时重新 `wx.login` 并登录一次再重试；仍失败则提示重新登录。`downloadFile` 当前只看状态码 200，也要单独处理 401。
4. 真机不能用 `127.0.0.1`，需把 `apiBase` 改为 `https://<域名>/api`，并在微信公众平台配置 request/uploadFile/downloadFile 合法域名。开发者工具可用 SSH 隧道继续用本地地址。
5. 非法/静音/不在 5–15 秒/超过 10 MB 的文件在上传阶段返回 400，`detail` 是可直接展示的原因；即使 style 选 `demo` 也会校验。上传成功返回 201。
6. 用户隔离已生效：列表只返回自己的作品；访问他人录音/任务返回 404；删除自己的作品返回 204 且幂等。
7. local 模式下不带 Token 的请求会落到 `local:demo`，只能用于联调；生产必须设置 `SNOW_AUTH_MODE=wechat`。

联调地址：`http://127.0.0.1:8000/api`（先建立 SSH 隧道）。生产仍缺真实 AppID/Secret 和 HTTPS 域名。

## 给 C（音乐引擎）

`music_engine/` 对外接口约定：

- `pipeline.generate(audio, style) -> bytes`
- `preprocessing.decode(audio) -> (samples, 16000)`
- 输入错误抛 `AudioInputError`

B 侧当前调用方式：

- 上传接口会调用 `decode` 做预检；`AudioInputError` 的原因会直接返回给 A（400）。缺少 FFmpeg 返回 503。
- 上传预检会 decode 一次；`baseline` 生成时会再次 decode，同一录音共解码两次。
- 生成在后台线程中执行，默认 90 秒超时；超时后线程无法终止，且不自动重试；非超时异常重试 1 次。
- 修改 `decode` 的时长/静音判定、异常类型或 `generate` 的签名前，请先同步 B。

## 涉及文件

- 后端：`backend/auth.py`、`backend/config.py`、`backend/main.py`、`backend/models.py`、`backend/services.py`、`backend/store.py`、`backend/tasks.py`
- 联调与测试：`main.py`、`tests/test_contracts.py`、`tests/test_demo.py`、`tests/test_tasks.py`
- 文档/配置：`README.md`、`docs/api.md`、`.env.example`、`.gitignore`
- 运行说明：`RUNNING.md`
- 部署：`deploy/Dockerfile`、`deploy/first-snow-music.service`
- 未改：`miniprogram/`（`music_engine/` 已由开发者 C 升级，见 `交付说明.md`）
