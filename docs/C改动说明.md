# C 接入改动说明

> 结论：C 的引擎代码没有改动。本文只整理本次集成时，为了接入 C 而改动的 B 后端、A 小程序和配置；C 引擎自己的详细交付内容见 [交付说明.md](../交付说明.md)、[验证记录.md](../验证记录.md) 和 [docs/风格开放说明.md](风格开放说明.md)。

## C 侧未改

以下 10 个引擎文件与 C 的交付包逐字节一致，集成时没有编辑：

- `music_engine/__init__.py`
- `music_engine/generation.py`
- `music_engine/generation_midigpt.py`
- `music_engine/pipeline.py`
- `music_engine/pitch_correction.py`
- `music_engine/preprocessing.py`
- `music_engine/synthesis.py`
- `music_engine/transcription.py`
- `music_engine/transcription_crepe.py`
- `music_engine/transcription_transcpybe.py`

C 的 `scripts/download_models.py`、引擎测试、实验资料、`交付说明.md`、`验证记录.md` 和 `docs/风格开放说明.md` 也一并纳入；其中三份文档只补了“已集成”的说明。

## 为接入 C 而改动的部分

### B 后端

| 文件 | 改动 |
|---|---|
| `backend/models.py` | `Style` 从 `demo/baseline` 放开为 `demo/baseline/calm/bright`。 |
| `backend/main.py` | 上传扩展名增加 `.m4a`；上传时调用 C 的 `decode` 做校验。 |
| `backend/requirements.txt` | 新增 `transcpybe[crepe]` 与 `midigpt[inference]` 依赖。 |
| `.env.example` | 新增 `SNOW_MIDIGPT_MODEL`、`SNOW_PITCH_CORRECT` 配置项。 |
| `.gitignore` | 忽略 `models/`、模型分片和 demo 输出。 |
| `deploy/Dockerfile` | 安装 `libgomp1`，增加 `/app/models` 模型目录/卷。 |
| `tests/test_demo.py` | 增加新风格接口、M4A 上传和 demo 无录音的接口测试。 |
| `tests/test_store.py` | 增加旧库任务迁移测试（与 C 无关，属于本次后端修复）。 |

C 自带的 `tests/test_generation*.py`、`test_pitch_correction.py`、`test_transcription_*.py` 和 `test_contracts.py` 中的 M4A 用例原样并入。

### A 小程序

| 文件 | 改动 |
|---|---|
| `miniprogram/pages/create/create.wxml` | 增加续写风格选择器，展示当前风格与 demo/真实续写区别。 |
| `miniprogram/pages/create/create.js` | demo 可不带录音；按录音续写按 baseline/calm/bright 提交，并在结果区显示风格。 |
| `miniprogram/pages/create/create.wxss` | 风格选择器样式。 |
| `miniprogram/pages/works/works.js`、`works.wxml` | 作品列表显示 C 风格的中文名。 |
| `miniprogram/services/api.js` | 透传 style，并在请求中对 `calm/bright` 不额外限制。 |

A 的登录、9 接口、任务状态和 demo 无录音属于 A/B 互联改动，不改变 C 引擎。

### 模型与运行

- 模型不提交 Git：`models/yellow_medium-final.safetensors`（默认，约 334 MB）、`models/yellow_small-final.safetensors`（备用，约 79 MB）。
- 可用 `SNOW_MIDIGPT_MODEL` 指定模型路径；`SNOW_PITCH_CORRECT=0` 可关闭音准校正。
- 没有模型、没有 `transcpybe` 或 `midigpt` 时，引擎自动回退规则续写和 FFT 转写。

## 验证结果

- C 交付时报告 46 个测试；本次集成后新增 3 个 B 侧测试，当前共 **49 个 unittest**。
- 已在 **Python 3.12** 和 **Python 3.14** 下通过全部 49 个测试（装齐依赖并放好模型）。
- baseline、calm、bright 三种风格都输出 **480000 帧 / 16 kHz / 单声道 / 16-bit / 960044 字节**，即精确 30 秒。
- `main.py check` 输出 `style=baseline`、`frames=480000`、`endpoints=9`。

## 相关文件

- `交付说明.md`、`验证记录.md`：C 的完整交付说明与实验记录。
- `docs/风格开放说明.md`：三种风格的用途和 A/B 接入状态。
- `docs/A与B文件整理.md`：A/B 文件归属和 A 的改动说明。
- `docs/A代码改动.diff`：A 的原交付文件到最终仓库的逐行差异。
- `RUNNING.md`：模型、依赖和运行步骤。
