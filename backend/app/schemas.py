import json
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, field_validator

from .config import OVERLAY_STYLES, VOICE_ENGINE_VALUES, VSR_INPAINT_MODES
from .models import Project, Segment


class SegmentOut(BaseModel):
    id: str
    type: str
    source_text: str
    target_text: str
    start: float
    end: float
    bbox: Optional[list[float]] = None
    style: Optional[dict] = None
    status: str
    skip: bool
    has_tts: bool

    @classmethod
    def from_orm_segment(cls, s: Segment) -> "SegmentOut":
        return cls(
            id=s.id,
            type=s.type,
            source_text=s.source_text or "",
            target_text=s.target_text or "",
            start=s.start or 0.0,
            end=s.end or 0.0,
            bbox=json.loads(s.bbox_json) if s.bbox_json else None,
            style=json.loads(s.style_json) if s.style_json else None,
            status=s.status,
            skip=bool(s.skip),
            has_tts=bool(s.tts_path),
        )


class ProjectOut(BaseModel):
    id: str
    name: str
    status: str
    stage: str
    progress: int
    error: str
    duration: float
    source_lang: str
    target_lang: str
    output_ready: bool

    @classmethod
    def from_orm_project(cls, p: Project) -> "ProjectOut":
        return cls(
            id=p.id,
            name=p.name,
            status=p.status,
            stage=p.stage or "",
            progress=p.progress or 0,
            error=p.error or "",
            duration=p.duration or 0.0,
            source_lang=p.source_lang or "",
            target_lang=p.target_lang or "ko",
            output_ready=bool(p.output_filename),
        )


class ProjectDetailOut(ProjectOut):
    segments: list[SegmentOut] = []

    @classmethod
    def from_orm_project(cls, p: Project) -> "ProjectDetailOut":
        base = ProjectOut.from_orm_project(p)
        return cls(
            **base.model_dump(),
            segments=[SegmentOut.from_orm_segment(s) for s in p.segments],
        )


class SegmentUpdate(BaseModel):
    target_text: Optional[str] = None
    type: Optional[str] = None
    skip: Optional[bool] = None
    status: Optional[str] = None


class GenerateRequest(BaseModel):
    """「生成本地化视频」请求体（可选）。

    inpaint_mode: Phase 2 去字算法，按次覆盖；省略/空串时后端回退到 settings.vsr_inpaint_mode。
        必须是 VSR_INPAINT_MODES 之一，否则返回 422。
    overlay_font: Phase 2 译文字体路径，按次覆盖；省略/空串时后端回退到 settings.overlay_font_path。
        若提供则该路径必须在本机存在（通常来自 GET /api/fonts 列表），否则返回 422。
    overlay_style: Phase 2 贴图风格 flat | fused，按次覆盖；省略/空串时回退 settings.overlay_style。
    voice_engine: 配音工具，按次覆盖；省略/空串时后端回退到 settings.generate_mode + settings.tts_provider。
        必须是 VOICE_ENGINE_VALUES 之一（见 GET /api/voice-engines），否则返回 422。
        后端会把它解析成 (generate_mode, tts_provider) 组合（见 config.resolve_voice_engine）。
    """

    inpaint_mode: Optional[str] = None
    overlay_font: Optional[str] = None
    overlay_style: Optional[str] = None
    voice_engine: Optional[str] = None

    @field_validator("inpaint_mode")
    @classmethod
    def _check_inpaint_mode(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        if v not in VSR_INPAINT_MODES:
            raise ValueError(
                f"非法去字算法：{v}（允许：{', '.join(VSR_INPAINT_MODES)}）"
            )
        return v

    @field_validator("overlay_font")
    @classmethod
    def _check_overlay_font(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        # 必须是本机存在的字体文件（前端只会传 /api/fonts 返回的路径）。
        if not Path(v).is_file():
            raise ValueError(f"字体文件不存在：{v}")
        return v

    @field_validator("overlay_style")
    @classmethod
    def _check_overlay_style(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip().lower()
        if not v:
            return None
        if v not in OVERLAY_STYLES:
            raise ValueError(
                f"非法贴图风格：{v}（允许：{', '.join(OVERLAY_STYLES)}）"
            )
        return v

    @field_validator("voice_engine")
    @classmethod
    def _check_voice_engine(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        if v not in VOICE_ENGINE_VALUES:
            raise ValueError(
                f"非法配音工具：{v}（允许：{', '.join(VOICE_ENGINE_VALUES)}）"
            )
        return v
