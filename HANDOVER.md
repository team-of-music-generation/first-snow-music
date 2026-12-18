# first-snow-music 交接单（A/B/C 集成版）

- 日期：2026-12-18
- 读者：sm、A（小程序）、C（音乐引擎）
- 分支：`b/integrate-ac`
- 仓库：<https://github.com/team-of-music-generation/first-snow-music>
- 当前状态：A、C 交付已合并且 B 已补齐适配；`main.py check` 输出 `endpoints=9`、30 秒 WAV；完整依赖和模型环境下 49 个 unittest 通过。
- 快速运行：见 `RUNNING.md`；接口约定：见 `docs/api.md`。

## 集成结果

| 角色 | 完成内容 |
|---|---|
| A 小程序 | 已接入 B 的 9 个接口；自动 `wx.login → /api/login`、Bearer 鉴权、401 重登；示例旋律无需录音；按录音续写可选中性/舒缓/明亮；结果区与作品列表显示风格；保留录音、选文件、对比播放、导出分享。 |
| B 后端 | 保留多人基础能力（登录、用户隔离、SQLite 持久化、上传校验、任务超时/重试）；新增 baseline/calm/bright 风格、M4A 上传、demo 无录音创建任务及旧库迁移。 |
| C 引擎 | 已合并 transcPybe（CREPE）转写、MIDI-GPT（yellow_medium/small）续写、音准校正与规则/FFT 回退；支持 WAV/MP3/M4A 和三种真实风格。 |

## 主要改动文件

- A 客户端：`miniprogram/` 全部页面、`miniprogram/services/api.js`、`miniprogram/app.js`、`project.config.json`。
- B 适配：`backend/main.py`、`backend/models.py`、`backend/store.py`、`main.py`、`tests/test_demo.py`、`tests/test_store.py`。
- C 引擎：`music_engine/generation.py`、`pipeline.py`、`preprocessing.py`、`generation_midigpt.py`、`pitch_correction.py`、`transcription_crepe.py`、`transcription_transcpybe.py`。
- 依赖与测试：`backend/requirements.txt`、`tests/test_generation.py`、`tests/test_generation_midigpt.py`、`tests/test_pitch_correction.py`、`tests/test_transcription_crepe.py`、`tests/test_transcription_transcpybe.py`、`tests/test_contracts.py`。
- 工具与资料：`scripts/download_models.py`、`experiments/`、`analyze_humming.py`、`run_demo.py`、`docs/风格开放说明.md`、`交付说明.md`、`验证记录.md`。
- 运行与部署：`README.md`、`RUNNING.md`、`docs/api.md`、`.env.example`、`.gitignore`、`deploy/Dockerfile`。

更细的文件归属见 `docs/A与B文件整理.md`；A 的逐行改动见 `docs/A代码改动.diff`；C 引擎本身未改，只列接入时改动的 B/A 部分见 `docs/C改动说明.md`。

说明：A 原交付 README 中的 8 接口说明未直接沿用，已按 B 当前 9 接口约定适配；以 `docs/api.md` 和本单为准。

## sm 关注

- 分支 `b/integrate-ac` 基于原多人后端分支，整体相对 `main` 可看到 A/B/C 的全部改动；提交后可在 GitHub 的 Compare 页查看文件差异。
- 测试环境：装齐 `backend/requirements.txt` 并放入 `models/` 后，Python 3.12 与 3.14 下 49 个测试全部通过；`main.py check` 使用真实 C 引擎输出 `style=baseline`、`frames=480000`、`endpoints=9`。
- 模型 `models/yellow_medium-final.safetensors`（约 334 MB）和 `yellow_small-final.safetensors`（约 79 MB）不提交 Git；可从提供方拷贝，或按 `交付说明.md` / `RUNNING.md` 使用 `scripts/download_models.py` 下载。没有模型时引擎自动回退规则版。
- 生产仍需真实微信 AppID/Secret、HTTPS 域名和微信公众平台合法域名；本次未修改线上服务器，服务器仍是旧的多人后端版本。
- 真机/微信开发者工具中的页面交互本次未实际点验；小程序 API 层、登录重试、创作页提交流程已用模拟 wx 环境的 Node 脚本验证，需 A/SM 在开发者工具中走一遍真实页面。
- 完整 C 引擎依赖较大（torch、transcPybe、midigpt），服务器部署前需安装依赖并拷贝模型；当前测试服务器环境未安装这些新依赖。

## 给 A

- `services/api.js` 已改为 9 个接口，并在首次受保护请求时自动 `wx.login → POST /login`；token 存在本地存储。`wx.request`、`wx.uploadFile`、`wx.downloadFile` 都会带 `Authorization: Bearer`，401 自动重登并重试一次。本地 `127.0.0.1/localhost` 下若 `wx.login` 失败，会用 `local-debug` code 兜底（仅 local 后端有效）。
- 创作页的“示例旋律”不发 `audio_id`（后端 demo 不依赖录音）；“按录音续写”会先上传音源，再按选择的 `baseline/calm/bright` 创建任务；同一音源会复用 `audio_id`。
- 任务状态已改为 B 的 `queued/running/succeeded/failed`；作品列表接口返回 Task 数组，已按此适配。
- `project.config.json` 当前使用 A 的 AppID `wx9b537a93503ffc93`；如果你没有该 AppID 权限，换成自己的 AppID/测试号。真机必须把 `app.js` 的 `apiBase` 改为 HTTPS 域名，并在公众平台配置合法域名。

## 给 C

- 引擎对外接口保持 `pipeline.generate(audio, style)`、`preprocessing.decode(audio)`、`AudioInputError` 不变；B 已接入 `Style = demo/baseline/calm/bright`，并允许 demo 不传录音。
- 模型默认优先 `models/yellow_medium-final.safetensors`，其次 `yellow_small-final.safetensors`，可用 `SNOW_MIDIGPT_MODEL` 覆盖；`SNOW_PITCH_CORRECT=0` 可关闭音准校正。
- B 的上传阶段会先调用 `decode`，生产任务时 `baseline/calm/bright` 会再次 decode；C 侧的测试和 `scripts/download_models.py` 已随库保留。
- 你的 `交付说明.md`、`验证记录.md` 和 `docs/风格开放说明.md` 已纳入项目；集成后测试由 46 个增加到 49 个（新增 B 侧 demo 无录音、新风格和旧库迁移测试）。

## 本机复现

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
# 放入 models/ 后：
.venv/bin/python main.py check --output preview.wav
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python main.py
```

Windows 命令和其他环境说明见 `RUNNING.md`。
