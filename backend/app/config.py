import sys
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

# 源码/开发模式：BASE_DIR == backend 目录（backend/app/config.py -> parent.parent）。
BASE_DIR = Path(__file__).resolve().parent.parent

# 运行根：开发模式与 BASE_DIR 一致（行为不变）；打包成 exe（PyInstaller, sys.frozen）时
# 改为可执行文件所在目录，使 .env 与可写的 data/ 目录都落在 exe 同级（_internal 内的源码只读）。
if getattr(sys, "frozen", False):
    APP_ROOT = Path(sys.executable).resolve().parent
else:
    APP_ROOT = BASE_DIR

DATA_DIR = APP_ROOT / "data"
PROJECTS_DIR = DATA_DIR / "projects"

# VSR 去字（inpaint）算法的合法取值。用于校验「按次生成」时前端传入的算法选择。
VSR_INPAINT_MODES = ("sttn-auto", "sttn-det", "lama", "propainter", "opencv")

# Phase 2 贴图风格：flat=平面 PNG 直贴；fused=逐帧采样背景 + 圆角衬底 + 阴影融合。
OVERLAY_STYLES = ("flat", "fused")

# 「配音工具」按次选择：把单个 UI 选项映射到 (generate_mode, tts_provider) 组合。
# 省略/None 时后端回退到 settings.generate_mode + settings.tts_provider（即 .env 默认）。
# requires_key 标明该选项需要哪个密钥才能用（None=无需 Key，永远可用）。
VOICE_ENGINES = (
    {
        "value": "dubbing",
        "label": "ElevenLabs Dubbing（保留原音色+背景音乐）",
        "generate_mode": "dubbing",
        "tts_provider": None,  # dubbing 不走逐段 TTS，provider 无意义
        "requires_key": "elevenlabs",
    },
    {
        "value": "tts:elevenlabs",
        "label": "ElevenLabs 逐段配音",
        "generate_mode": "tts",
        "tts_provider": "elevenlabs",
        "requires_key": "elevenlabs",
    },
    {
        "value": "tts:gemini",
        "label": "Gemini 配音（用 Gemini Key）",
        "generate_mode": "tts",
        "tts_provider": "gemini",
        "requires_key": "gemini",
    },
    {
        "value": "tts:edge",
        "label": "edge-tts（微软免费）",
        "generate_mode": "tts",
        "tts_provider": "edge",
        "requires_key": None,
    },
    {
        "value": "tts:openai",
        "label": "OpenAI TTS",
        "generate_mode": "tts",
        "tts_provider": "openai",
        "requires_key": "openai",
    },
)
# 合法的「配音工具」取值集合，供 schema 校验用。
VOICE_ENGINE_VALUES = tuple(e["value"] for e in VOICE_ENGINES)


def resolve_voice_engine(value: str | None) -> tuple[str | None, str | None]:
    """把「配音工具」选项解析为 (generate_mode, tts_provider)。

    None/空/未知值返回 (None, None)，让调用方回退到 settings 默认（不抛错——
    schema 已做合法性校验，这里只做纯映射，调用方负责回退逻辑）。
    """
    if not value:
        return None, None
    for e in VOICE_ENGINES:
        if e["value"] == value:
            return e["generate_mode"], e["tts_provider"]
    return None, None


def voice_engine_options() -> list[dict]:
    """返回「配音工具」选项列表 {value,label,available}，available 依据所需 Key 是否已配置。

    elevenlabs/dubbing 需 ELEVENLABS_API_KEY；gemini 需 GEMINI_API_KEY；
    openai 需 OPENAI_API_KEY；edge 永远可用。供 GET /api/voice-engines 使用。
    """
    key_map = {
        "elevenlabs": settings.elevenlabs_api_key,
        "gemini": settings.gemini_api_key,
        "openai": settings.openai_api_key,
    }
    out: list[dict] = []
    for e in VOICE_ENGINES:
        req = e["requires_key"]
        available = True if req is None else bool((key_map.get(req) or "").strip())
        out.append(
            {"value": e["value"], "label": e["label"], "available": available}
        )
    return out


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(APP_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ===== 供应商选择（每个阶段可独立切换）=====
    # asr: faster_whisper(本地免费) | openai
    asr_provider: str = "faster_whisper"
    # ocr: rapidocr(本地免费,默认) | paddleocr(本地免费) | openai
    ocr_provider: str = "rapidocr"
    # translate: gemini(默认) | openai
    translate_provider: str = "gemini"
    # tts: elevenlabs(默认,需 Key) | edge(本地免费) | gemini(复用 Gemini Key) | openai
    tts_provider: str = "elevenlabs"

    # ===== Google Gemini（翻译/分类，默认）=====
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    # Gemini 原生 TTS（TTS_PROVIDER=gemini 时生效，复用上面的 GEMINI_API_KEY）。
    # 模型为 preview、受配额限制；voice 为 30 个预置音色之一（Kore/Puck/Charon/Aoede...）。
    gemini_tts_model: str = "gemini-2.5-flash-preview-tts"
    gemini_tts_voice: str = "Kore"

    # ===== faster-whisper（本地 ASR）=====
    # 模型大小：tiny/base/small/medium/large-v3，首次运行自动下载
    faster_whisper_model: str = "small"
    faster_whisper_device: str = "cpu"        # cpu | cuda
    faster_whisper_compute_type: str = "int8"  # int8(cpu) | float16(gpu)

    # ===== edge-tts（本地韩语配音，免 Key 兜底）=====
    # 女声 ko-KR-SunHiNeural / 男声 ko-KR-InJoonNeural
    edge_tts_voice: str = "ko-KR-SunHiNeural"

    # ===== ElevenLabs（默认 TTS，高质量多语种，需 Key）=====
    # 申请 Key：https://elevenlabs.io ；voice_id 可在网站 Voice Library 复制
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "21m00Tcm4TlvDq8ikWAM"  # 默认公共多语种音色，可覆盖
    elevenlabs_model: str = "eleven_multilingual_v2"   # 多语种模型（支持韩语），可配置

    # ===== OpenAI（可选备用，全部阶段都有 openai 备选实现）=====
    openai_api_key: str = ""
    openai_base_url: str | None = None

    asr_model: str = "whisper-1"
    vision_model: str = "gpt-4o"
    translate_model: str = "gpt-4o"
    tts_model: str = "tts-1"
    tts_voice: str = "alloy"

    # ===== 生成模式（口播本地化方式）=====
    # tts:     逐段 TTS 重新配音（原有默认行为，可免费/离线兜底，但会丢失原说话人音色与背景音乐）
    # dubbing: 调用 ElevenLabs Dubbing 对整段视频配音（保留原说话人音色 + 背景音乐/音效，
    #          再把配音音轨合到原视频 + 烧录画面字幕）。需 Key，且按时长消耗额度（通常需 Creator+ 套餐）。
    # 默认走 dubbing（用户要求的混合方案）；要回退到原免费/逐段配音链路，设 GENERATE_MODE=tts。
    generate_mode: str = "dubbing"

    # ===== ElevenLabs Dubbing（generate_mode=dubbing 时生效）=====
    # 是否给 Dubbing 输出加水印：默认 True。我们只取配音音轨合到“原始干净视频”，
    # 水印在输出视频里、不会进入最终成品，但开启可降低额度消耗，故推荐保持 True。
    dubbing_watermark: bool = True
    # 说话人数量：0 = 自动检测
    dubbing_num_speakers: int = 0
    # 是否丢弃背景音：保留 BGM/音效请保持 False
    dubbing_drop_background_audio: bool = False
    # 轮询配音完成的最长等待（秒）与轮询间隔（秒）
    dubbing_timeout_sec: int = 1800
    dubbing_poll_interval_sec: int = 5
    # 实验性：用校对后的译文驱动配音（manual + CSV）。官方标注 manual 为实验特性、不建议生产使用，
    # 故默认 False（走自动模式：ElevenLabs 自带 ASR+翻译+配音）。
    dubbing_use_reviewed_csv: bool = False

    # ===== Phase 2：画面文字替换（抹除原文 + 贴译文）=====
    # 总开关（默认 False）：True 时在生成阶段对「未跳过且有译文」的 ui/subtitle 片段
    # 做画面内替换（VSR 抹除原文 → Pillow 排版译文 → ffmpeg 按时间区间叠加）。
    # 默认关闭，确保 Phase 1（ASR→翻译→校对→配音/字幕）链路完全不受影响。
    ui_text_replace: bool = False
    # VSR（video-subtitle-remover）调用配置。VSR 跑在它自己的 CUDA 环境里，
    # 通过 subprocess 调用，不把 torch/paddle/CUDA 依赖塞进本后端 requirements.txt。
    # vsr_python：VSR 自带环境里的 python.exe 绝对路径；vsr_main：VSR 的 backend/main.py 绝对路径。
    vsr_python: str = ""
    vsr_main: str = ""
    # 去字算法「默认值」：sttn-auto(真人视频快) | sttn-det | lama(动画/图片好) | propainter(剧烈运动,吃显存) | opencv
    # 注意：前端「生成本地化视频」时可按次覆盖该算法（见 POST /generate 的 inpaint_mode）；
    # 此处仅作为未指定时的兜底默认。合法取值见模块级 VSR_INPAINT_MODES。
    vsr_inpaint_mode: str = "sttn-auto"
    # 抹除区域在 bbox 像素框基础上向四周外扩的像素数（确保完全覆盖原文），会按帧尺寸裁剪。
    vsr_region_pad_px: int = 6

    # ===== Phase 2：译文排版/贴图（Pillow）=====
    # 韩文可显示字体路径，默认 Windows 自带「Malgun Gothic」。
    overlay_font_path: str = r"C:\Windows\Fonts\malgun.ttf"
    overlay_text_color: str = "#FFFFFF"      # 文字颜色
    overlay_stroke_color: str = "#000000"    # 描边颜色（提升可读性）
    overlay_stroke_width: int = 0            # 0=按字号自动取描边宽度；>0=固定像素
    overlay_bg_color: str = "#000000"        # 文字底色（半透明衬底）
    overlay_bg_opacity: float = 0.0          # 衬底不透明度 0~1，0=无衬底
    overlay_max_font_px: int = 96            # 自动缩放的字号上限
    overlay_min_font_px: int = 10            # 自动缩放的字号下限
    # 贴图融合风格（fused=默认）：逐帧在贴图区域采样背景、模糊圆角衬底、自适应字色、柔和阴影。
    overlay_style: str = "fused"             # flat | fused
    overlay_backdrop_opacity: float = 0.65   # fused 衬底不透明度 0.5~0.8
    overlay_backdrop_blur: int = 8           # fused 背景采样模糊半径（px，仅作用于贴图小区域）
    overlay_backdrop_radius: int = 8         # fused 圆角衬底半径（px）
    overlay_shadow: bool = True              # fused 是否加柔和投影（替代硬描边）

    # ===== 业务配置 =====
    source_lang: str = ""        # 留空=自动识别
    target_lang: str = "ko"
    ocr_frame_interval: float = 1.5

    database_url: str = f"sqlite:///{(DATA_DIR / 'app.db').as_posix()}"


settings = Settings()

# 目标语言中文名映射，用于给翻译/分类模型的 prompt
LANG_NAMES = {
    "ko": "韩语（한국어）",
    "ja": "日语",
    "en": "英语",
    "vi": "越南语",
    "id": "印尼语",
    "th": "泰语",
    "es": "西班牙语",
}


def ensure_dirs() -> None:
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)


def project_dir(project_id: str) -> Path:
    d = PROJECTS_DIR / project_id
    d.mkdir(parents=True, exist_ok=True)
    return d
