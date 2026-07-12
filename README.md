# 视频多语言本地化工具 — Phase 1

上传视频 → 自动抽音频/画面文字 → 识别(ASR/OCR) → 分类(口播/字幕/UI) → 翻译为韩语 →
人工校对 → 一键生成（TTS 配音 + 字幕烧录 + 音视频合成）→ 下载本地化视频。

> Phase 1 范围：跑通全链路，目标语言韩语。画面文字（UI）**先做识别+翻译+可校对**，
> 暂不做"画面内原文替换"（那是 Phase 2）。烧录的是翻译后的**字幕**，口播替换为 TTS 配音。

## 技术栈

- 后端：FastAPI + SQLAlchemy(SQLite) + 自带 ffmpeg（`imageio-ffmpeg`，免系统安装）
- 云能力：全部走 OpenAI —— Whisper(ASR) / GPT-4o 视觉(OCR) / GPT-4o(翻译) / TTS(配音)
- 前端：Vite + React + TypeScript

## 准备

只需要一个 **OpenAI API Key**。

```bash
# 后端
cd backend
copy .env.example .env        # Windows；macOS/Linux 用 cp
# 编辑 .env，填入 OPENAI_API_KEY
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
```

## 运行

开两个终端：

```bash
# 终端 1：后端 (http://localhost:8000)
cd backend
.venv\Scripts\activate
uvicorn app.main:app --reload --port 8000
```

```bash
# 终端 2：前端 (http://localhost:5173)
cd frontend
npm install
npm run dev
```

浏览器打开 http://localhost:5173 ，上传一个视频即可。

## 一键启动（推荐给非开发使用）

不想开两个终端？有两种"单进程"方案，最终都只跑**一个**服务，UI 与 `/api` 同源在
**http://localhost:8123** （前端由 FastAPI 直接提供，无需 vite 代理）。开发流程不受影响。

### 方案 A：双击 `启动.bat`（最简单，免打包）

1. 直接双击仓库根目录的 **`启动.bat`**（或 ASCII 名的 `start_app.bat`，内容相同）。
2. 脚本会自动：若 `frontend\dist` 不存在则先 `npm install`（缺 `node_modules` 时）+ `npm run build`
   构建一次前端 → 用现有 venv 以**不带 `--reload`** 的方式启动后端（端口 8123）→ 等几秒
   自动打开浏览器到 http://localhost:8123 。
3. 关闭弹出的"Video Localizer Backend"窗口即可停止服务。

> 前提：`backend\.venv` 已存在并装好依赖、`backend\.env` 已填好 Key；机器有 Node.js（仅首次构建前端时需要）。
> 首次构建前端会花一点时间，之后会跳过直接启动。

### 方案 B：打包成真正的 `.exe`（一次性、较重）

产出一个独立的 `VideoLocalizer.exe`（PyInstaller，**ONEDIR** 模式，不是单文件），启动后同样在
http://localhost:8123 提供 UI + API。步骤（在装好后端 venv 的机器上）：

```bat
REM 1) 先构建前端（必须）
cd frontend
npm install
npm run build
cd ..

REM 2) 安装 PyInstaller（一次性，build_exe.bat 也会自动装）
backend\.venv\Scripts\python.exe -m pip install pyinstaller

REM 3) 双击或运行 build_exe.bat 进行打包
build_exe.bat
```

打包完成后：

- 运行 `backend\dist\VideoLocalizer\VideoLocalizer.exe`（双击即可）。
- **务必**把 `backend\.env` 复制到 `VideoLocalizer.exe` 同级目录（`VideoLocalizer` 文件夹内），
  否则读不到 API Key；可写的 `data\` 目录也会建在 exe 同级。
- **注意**：ASR/OCR 模型（faster-whisper / rapidocr 等）仍会在**首次运行联网下载**；
  打 exe 是一次性的重活，日常用 `启动.bat` 更轻。

> 说明：单进程静态托管的原理——`main.py` 在注册完所有 `/api` 路由后，若发现 `frontend/dist`
> 就把它挂到根路径 `/`：`/assets/*` 走 StaticFiles，其余非 `/api`、非 `/docs` 的 GET 请求命中真实
> 文件则直接返回、否则回退 `index.html`（支持 react-router 的 `/project/:id` 客户端路由）。
> `/api/*` 与 `/docs`、`/openapi.json` 因注册在前且有双保险守卫，**不会被静态挂载遮蔽**。
> 找不到 `frontend/dist` 时跳过挂载（开发模式继续用 vite），并打印一行提示。

## TTS 配音供应商

默认使用 **ElevenLabs**（高质量多语种，支持韩语，需 Key）。使用前在 `backend/.env` 填入 `ELEVENLABS_API_KEY`，
可选地用 `ELEVENLABS_VOICE_ID` 指定音色、`ELEVENLABS_MODEL` 指定模型（默认 `eleven_multilingual_v2`）。
若想免费/离线兜底，把 `TTS_PROVIDER=edge` 即可回退到免费的微软 edge-tts（无需 Key）。
也可设 `TTS_PROVIDER=gemini` 用 **Gemini 原生 TTS**（复用同一个 `GEMINI_API_KEY`，无需额外 Key；
`GEMINI_TTS_MODEL` 默认 `gemini-2.5-flash-preview-tts`、`GEMINI_TTS_VOICE` 默认 `Kore`，preview 受配额限制）。

## 生成模式：GENERATE_MODE（混合配音 vs 逐段 TTS）

口播本地化有两种模式，用 `backend/.env` 的 `GENERATE_MODE` 切换（`GENERATE_MODE` / `TTS_PROVIDER` 仅为默认值，
编辑页「生成」旁的「配音工具」下拉框可按次覆盖，选项见 `GET /api/voice-engines`）：

- **`dubbing`（默认，混合模式）**：把整段视频交给 **ElevenLabs Dubbing**，它做 说话人分离→ASR→翻译→
  语音合成，**保留原说话人音色 + 背景音乐/音效**；我们再把配音**音轨**合到**原始视频**上，并照旧
  **烧录画面字幕（OCR 校对译文驱动）**。即"原声音色 + BGM 的配音" + "翻译后的画面字幕"。
- **`tts`（回退，免费/可离线）**：原有链路——逐段 TTS 重新配音并按原时长变速对齐，再合轨烧字幕。
  会丢失原音色与背景音乐，但无需 Dubbing 额度。

启用混合模式：在 `backend/.env` 填 `ELEVENLABS_API_KEY`，保持 `GENERATE_MODE=dubbing`，
`pip install -U elevenlabs`（需 2.x，含 Dubbing API），重启后端，重新点"生成"。
**回退**：把 `GENERATE_MODE=tts` 即可，其余链路完全不变。

要点 / 注意：
- 文件级配音通常需要 **Creator 及以上付费套餐**，按视频时长消耗额度；长视频建议先剪 2~3 分钟试跑。
- `DUBBING_WATERMARK=true`（默认）：水印只加在 Dubbing 的输出视频上，而我们**只取它的音轨**合到原始
  干净视频，**最终成品不含水印**，同时开水印能**降低额度消耗**，故推荐保持开启。
- `DUBBING_DROP_BACKGROUND_AUDIO=false`（默认）：保留 BGM/音效；设 true 会丢背景音（仅纯人声场景才考虑）。
- 校对译文：默认（自动模式）下口播部分由 **ElevenLabs 自带 ASR+翻译** 生成，**不使用**你校对的口播译文；
  画面字幕仍由你的校对译文烧录。实验开关 `DUBBING_USE_REVIEWED_CSV=true` 可改用校对译文驱动配音
  （manual+CSV），但官方标注 manual 为**实验特性、不建议生产使用**，默认关闭。

## Phase 2：画面文字替换（抹除原文 + 贴译文）— 默认关闭

把画面里的原文（卖点字幕、UI 角标等）**在帧内抹掉并换成韩文译文**，而不是另烧一条字幕。
这是项目最重的功能，**完全可选、默认关闭**，开启后才会触发，关闭时 Phase 1 链路一字不改。

**它做什么**：生成阶段产出本地化音轨后，对「未跳过且有译文」的 `ui` / `subtitle` 片段：
1. **抹除原文**：调用外部 [VSR（video-subtitle-remover）](https://github.com/YaoFANGUK/video-subtitle-remover)
   对这些片段的像素区域做 inpainting，得到去字幕视频（GPU 重活）。
2. **排版译文**：用 Pillow 把每段韩文译文渲染成与原文框等大的**透明 PNG**（自动缩字号 +
   按字符换行 + 居中 + 描边），字体默认 Windows 自带 **Malgun Gothic**。
3. **时间区间合成**：用 ffmpeg `overlay` 滤镜 + `enable='between(t,start,end)'` 把每张 PNG
   按各自时间段叠加到去字幕视频上，再合本地化音轨导出。

> **字幕烧录的决策**：开启 `UI_TEXT_REPLACE=true` 时**不再烧录 SRT**。因为 SRT 内容仅来自
> `subtitle` 类型的画面字幕，而它（连同 `ui` 角标）现在都改成了「帧内替换」，再烧 SRT 会与
> 贴图重叠；口播是音频（配音/TTS），本就不作为字幕烧录。关闭时一切照旧（仍烧画面字幕）。

**为什么用外部 VSR + subprocess**：VSR 需要 torch/paddle/CUDA，体量大、装在哪都挑环境。
我们把它装在**它自己的独立环境**里，本后端只通过子进程调用它的 CLI，**不把任何 GPU 依赖塞进
`backend/requirements.txt`**。Pillow 贴图与 ffmpeg 合成只用已有依赖。

### 启用步骤（需要一块 NVIDIA 显卡，本机为 4090）

1. **单独安装 VSR**（不要装进本项目的 venv）：到
   [VSR Releases](https://github.com/YaoFANGUK/video-subtitle-remover/releases) 下载与显卡匹配的
   预构建包——**40 系显卡用 `vsr-windows-nvidia-cuda-12.6.7z`**，解压即用（也可按其 README 用 conda
   从源码装）。记下两个路径：
   - VSR 环境里的 `python.exe`（预构建包内自带的 Python）
   - VSR 的 `backend/main.py`
2. 在 `backend/.env` 里设置：
   ```ini
   UI_TEXT_REPLACE=true
   VSR_PYTHON=D:\tools\vsr\python\python.exe          # 改成你的实际路径
   VSR_MAIN=D:\tools\video-subtitle-remover\backend\main.py
   VSR_INPAINT_MODE=sttn-auto                          # 仅作默认；编辑页可按次选择去字算法覆盖
   OVERLAY_FONT_PATH=C:\Windows\Fonts\malgun.ttf       # 韩文字体
   ```
   > 去字算法可在编辑页「生成本地化视频」旁的下拉框按次选择（lama/sttn-auto/sttn-det/propainter/opencv），
   > 不选则用 `VSR_INPAINT_MODE` 默认值。
   > 译文字体同样可在「生成」旁的「译文字体」下拉框按次选择（列表来自 `GET /api/fonts` 扫描本机韩文字体），
   > 不选则用 `OVERLAY_FONT_PATH` 默认值。
3. 重启后端，挑一段**短视频（建议 < 30 秒）**走完「处理 → 校对 → 生成」。生成时会多出
   「抹除画面原文(VSR/GPU) → 排版译文贴图 → 合成译文贴图」几步。
4. 不满意可调 `VSR_INPAINT_MODE`、`VSR_REGION_PAD_PX`，或在 VSR 的 `backend/config.py` 调速度/质量。

> 单独验证 VSR 是否可用：在 VSR 目录执行
> `VSR_PYTHON backend\main.py -i test.mp4 -o out.mp4 --inpaint-mode sttn-auto` 能跑通即可。
> **回退**：把 `UI_TEXT_REPLACE=false`（或留空 VSR 路径），生成行为与 Phase 1 完全一致。

## 使用流程

1. 首页上传视频，自动进入处理（抽音频→ASR→抽帧→OCR→分类→翻译）。
2. 处理完成后进入"待校对"，在右侧按 **口播 / 字幕 / UI** 分组：
   - 点时间码可跳转视频对应位置预览；
   - 编辑译文、改分类、勾选"跳过"或"已校对"。
3. 点"生成本地化视频"：逐段 TTS 配音并按原时长变速对齐 → 合成配音轨 → 烧录字幕 → 导出 mp4。
4. 完成后预览并下载。

## 目录结构

```
backend/
  app/
    main.py            FastAPI 入口
    config.py          配置(.env)
    db.py / models.py  SQLite 数据模型(Project/Segment)
    media.py           ffmpeg 封装(抽音频/帧、变速、合轨、烧录)
    providers/         OpenAI 客户端
    pipeline/
      asr.py           Whisper 口播转写
      ocr.py           视觉 OCR + 时间聚合
      classify.py      UI/字幕 分类
      translate.py     批量翻译
      tts.py           配音 + 时长对齐
      subtitles.py     SRT 生成
      erase.py         Phase 2：调用外部 VSR 抹除画面原文(subprocess,GPU)
      overlay.py       Phase 2：Pillow 渲染韩文译文透明 PNG
      runner.py        流水线编排(后台线程)
    api/projects.py    REST 接口
frontend/
  src/
    pages/HomePage.tsx    上传 + 项目列表
    pages/EditorPage.tsx  校对工作台 + 生成下载
    api.ts                接口封装
```

## 已知限制

- 画面文字替换（Phase 2）默认关闭；开启需单独装 VSR + NVIDIA 显卡（见上节）。适合
  **背景简单/静态**的广告素材，复杂动态背景或剧烈运动文字效果会下降（可试 `propainter` 模式）。
- 译文贴图按原文 bbox 等大渲染：原文框很小而译文很长时会自动缩到最小字号，可能偏小；
  必要时在校对台改短译文，或调 `OVERLAY_*` 样式。
- `GENERATE_MODE=tts` 时整段音轨替换为 TTS，原背景音乐会丢失；改用 `GENERATE_MODE=dubbing`（默认）
  即可走 ElevenLabs Dubbing 保留原音色 + 背景音乐（需 Key/额度）。
- TTS 时长对齐用变速，差异过大时（>1.8x/<0.6x）不强行贴合，建议人工改短译文。
- OCR/分类基于抽样帧与 LLM，存在误差，已支持人工在校对台修正分类与跳过。
```
