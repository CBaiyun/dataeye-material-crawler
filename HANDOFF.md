# 视频多语言本地化 — 项目交接文档

> **文档路径**：仓库根目录 `HANDOFF.md`（与 `README.md` 互补：README 面向快速上手，本文面向接手开发与运维）。
> **最后更新**：2026-07-13（Phase 1 全链路 + Phase 2 画面替换 + 多供应商 + 一键启动）

---

## 1. 项目目标

Web 端视频本地化工具，目标语言默认韩语（`TARGET_LANG=ko`），完整流程：

**上传视频 → 抽音频 / 抽帧 → ASR + OCR → 分类（口播 voiceover / 字幕 subtitle / UI）→ Gemini 翻译 → 人工校对 → 生成（配音 + 可选 Phase 2 画面内替换）→ 下载成品。**

| 阶段 | 能力 | 默认状态 |
|------|------|----------|
| Phase 1 | 识别、翻译、校对、TTS 或 Dubbing 配音、字幕烧录（关闭 Phase 2 时） | 已实现 |
| Phase 2 | VSR 抹除画面原文 + Pillow 融合贴图 + ffmpeg 区间叠加（`UI_TEXT_REPLACE`） | 已实现，**默认关闭** |
| Phase 3 | 更花哨的动态字幕 / Motion Graphics 风格 | 未做，规划中 |

---

## 2. 技术栈（当前准确）

| 层级 | 选型 |
|------|------|
| 后端 | **FastAPI** + **SQLAlchemy（SQLite）** + `imageio-ffmpeg` 自带 **ffmpeg 4.2.2**（免系统安装） |
| 前端 | **Vite + React + TypeScript** |
| ASR（默认） | **faster-whisper**（本地 CPU，首次自动下模型） |
| OCR（默认） | **rapidocr**（本地） |
| 翻译（默认） | **Google Gemini**（`GEMINI_MODEL` 默认 `gemini-3.5-flash`） |
| 口播配音 | **ElevenLabs Dubbing**（`GENERATE_MODE=dubbing`，保留原音色 + BGM）或逐段 **TTS**（ElevenLabs / edge-tts / Gemini TTS / OpenAI 可选） |
| Phase 2 抹字 | 外部 **[video-subtitle-remover (VSR)](https://github.com/YaoFANGUK/video-subtitle-remover)**，子进程调用 |
| Phase 2 贴图 | **Pillow** 融合样式（`flat` 平面 / `fused` 圆角衬底+阴影+自适应字色） |

**可插拔供应商**：`backend/app/providers/` + `backend/.env` 中 `ASR_PROVIDER` / `OCR_PROVIDER` / `TRANSLATE_PROVIDER` / `TTS_PROVIDER` 等；仍保留 OpenAI 实现作可选切换。

---

## 3. 环境与路径（本机参考）

### 3.1 本项目（后端 Python 3.11）

```bat
cd backend
copy .env.example .env
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

- 服务端口：**8123**（一键启动 / 生产式单进程）；开发双终端时后端也可用 8000 + 前端 5173。
- **切勿提交** `backend/.env`（已在 `.gitignore`）；密钥只放本地 `.env`。

### 3.2 前端（Node.js）

```bat
cd frontend
npm install
npm run dev
```

一键模式会构建 `frontend/dist`，由 FastAPI 静态托管，浏览器访问 **http://localhost:8123**。

### 3.3 VSR（独立 Python 3.12 + GPU）

VSR **不要**装进 `backend/.venv`。推荐：

- 仓库脚本：`install_vsr.ps1`（克隆到 `G:\video-subtitle-remover`，创建 `vsrEnv`）
- 在 `backend/.env` 配置（示例路径，按本机修改）：

```ini
UI_TEXT_REPLACE=true
VSR_PYTHON=G:\video-subtitle-remover\vsrEnv\Scripts\python.exe
VSR_MAIN=G:\video-subtitle-remover\backend\main.py
```

### 3.4 必填 / 常用环境变量

| 变量 | 说明 |
|------|------|
| `GEMINI_API_KEY` | 翻译必填（[Google AI Studio](https://aistudio.google.com/apikey)） |
| `ELEVENLABS_API_KEY` | 默认 TTS / Dubbing 需要 |
| `GENERATE_MODE` | `dubbing`（默认，混合配音）或 `tts`（逐段 TTS 兜底） |
| `UI_TEXT_REPLACE` | `false`（默认）仅 Phase 1；`true` 启用 Phase 2 |
| `OVERLAY_STYLE` | `fused`（默认）或 `flat` |

完整项见 `backend/.env.example`（**仅占位符，无真实 Key**）。

---

## 4. 一键启动与打包

### 4.1 `启动.bat` / `start_app.bat`

双击根目录 **`启动.bat`**（与 `start_app.bat` 等价）：

1. 若无 `frontend/dist` 则 `npm install` + `npm run build`
2. 使用 `backend\.venv` 启动 uvicorn（**无 `--reload`**），端口 **8123**
3. 自动打开浏览器

关闭标题为 “Video Localizer Backend” 的控制台窗口即停止服务。

**前提**：`backend\.venv` 已安装依赖、`backend\.env` 已配置 Key；本机已装 Node（仅首次构建前端）。

### 4.2 PyInstaller（可选）

```bat
build_exe.bat
```

产出 `backend\dist\VideoLocalizer\VideoLocalizer.exe`（ONEDIR）。须将 `backend\.env` 复制到 exe 同级目录；`data\` 写在 exe 旁。日常更推荐 `启动.bat`。

---

## 5. 核心功能说明

### 5.1 Phase 1 流水线

后台线程（`pipeline/runner.py`）顺序：抽音频 → ASR → 按间隔抽帧 → OCR → 规则 + LLM 分类 → Gemini 批量翻译 → 状态「待校对」。

生成阶段（`POST .../generate`）：

- **dubbing**：ElevenLabs Dubbing 整段配音 → 只取音轨合到**原始干净视频** → 画面字幕按校对结果烧录（Phase 2 关闭时）
- **tts**：逐段 TTS + 时长对齐 + 合轨 + 烧录字幕

### 5.2 编辑页「按次」选项（不改 .env）

生成按钮旁下拉框（单次覆盖默认值）：

| UI | 对应 API / 配置 |
|----|-----------------|
| 去字算法 | `vsr_inpaint_mode`：sttn-auto / sttn-det / lama / propainter / opencv |
| 译文字体 | `overlay_font_path`（`GET /api/fonts` 扫描本机韩文字体） |
| 配音工具 | `voice_engine`（`GET /api/voice-engines`：dubbing / elevenlabs / edge / gemini / …） |
| 贴图风格 | `overlay_style`：`flat` / `fused` |

### 5.3 取消生成

生成进行中可调用取消接口（前端已接），runner 会协作中断长时间步骤（含 Dubbing 轮询、VSR 子进程等，以实现为准见 `api/projects.py`）。

### 5.4 Phase 2：`UI_TEXT_REPLACE`

对未跳过且有译文的 `ui` / `subtitle` 片段：

1. `pipeline/erase.py` → VSR inpainting 抹除原文区域  
2. `pipeline/overlay.py` → Pillow 渲染透明 PNG（融合样式）  
3. `media.py` / ffmpeg → 按时间段 `overlay`，再 mux 本地化音轨  

开启 Phase 2 后**不再烧录 SRT**（避免与帧内贴图重叠）。关闭时行为与纯 Phase 1 一致。

---

## 6. 目录结构（视频本地化相关）

```
backend/
  app/
    main.py              # FastAPI；有 frontend/dist 时挂载静态站
    config.py            # .env 配置
    fonts.py             # 本机字体列表
    media.py             # ffmpeg 封装
    providers/           # ASR/OCR/翻译/TTS/Dubbing 多实现
    pipeline/
      runner.py          # 处理 + 生成编排
      erase.py / overlay.py
    api/projects.py      # REST
  .env.example
  requirements.txt
frontend/src/
  pages/HomePage.tsx
  pages/EditorPage.tsx
启动.bat / start_app.bat
build_exe.bat
install_vsr.ps1
```

仓库根目录另有历史 **DataEye 素材爬虫** 探测脚本（`dataeye_crawler.py`、`probe*.py` 等），与视频本地化 **无运行时依赖**，可视为同仓遗留工具。

---

## 7. 已知问题与限制

- **Phase 2 贴图**：`fused` 为圆角面板融合风，非 Motion Graphics 动态字效；Phase 3 规划更花哨样式。
- **ProPainter** 去字慢、吃显存；真人视频优先 `sttn-auto`，动画/静帧可试 `lama`。
- **VSR 内 Paddle** 在本机脚本中为 **CPU/GPU 混合安装**；若 OCR 检测偏慢可接受或调 VSR 配置。
- **ffmpeg 4.2.2** 随 Python 包捆绑，版本较旧但当前链路已验证。
- **团队云端部署 / 任务队列**：尚未做，多人在线需后续架构（见下节）。
- **Dubbing**：通常需 ElevenLabs 付费档；长视频先短样片试跑；`DUBBING_WATERMARK=true` 推荐保持（成品不含水印，仅降额度）。
- **TTS 时长拉伸**：极端比例会钳制，需人工改稿。

---

## 8. 后续接手建议

1. **E2E 质量**：用 15–30s 样片固定基准，调 OCR 抽帧间隔、分类 prompt、翻译 prompt、贴图 `OVERLAY_*`。
2. **Phase 2**：在 4090 上对比各 `vsr_inpaint_mode` 与 `OVERLAY_STYLE`；评估是否默认开启 `UI_TEXT_REPLACE`。
3. **Phase 3**：动效字幕 / 模板化样式（可能引入 Remotion 或预制 AE 模板，未选型）。
4. **团队使用**：对象存储 + 异步队列（Celery/RQ/云函数）、鉴权、多租户项目隔离。
5. **安全**：轮换曾误写入 `.env.example` 的 Key（若曾泄露）；永远只提交 `.env.example` 占位符。

---

## 9. Git / GitHub

- 忽略：`backend/.env`、`backend/data/`、`.venv`、`node_modules`、`frontend/dist`、VSR 的 `vsrEnv`（在 VSR 目录侧）、浏览器调试配置等（见 `.gitignore`）。
- 克隆后：`copy backend\.env.example backend\.env` 并填入 Key，再 `启动.bat`。

---

## 10. 快速排错

| 现象 | 检查 |
|------|------|
| 8123 无法访问 | 后端窗口是否仍在；端口占用 |
| 翻译失败 | `GEMINI_API_KEY`、`GEMINI_MODEL` |
| Dubbing 超时 | `DUBBING_TIMEOUT_SEC`、视频时长、ElevenLabs 额度 |
| Phase 2 报错 | `VSR_PYTHON` / `VSR_MAIN` 是否存在；GPU 驱动；先用 CLI 单测 VSR |
| 前端白屏 | 是否缺少 `frontend/dist`（一键启动会自动 build） |

---

*接手人请先读 `README.md` 跑通一键启动，再按需开启 `UI_TEXT_REPLACE` 与 Phase 2 测试。*
