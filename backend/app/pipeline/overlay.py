"""Phase 2 · 译文排版贴图：把每个待替换片段的韩文译文渲染成一张透明 PNG。

每张 PNG 的尺寸 = 该片段 bbox 还原到像素的大小；内部自动缩字号 + 按字符换行（韩文可按字符断行）
让文字尽量填满又不溢出框，居中显示，可选描边/半透明衬底提升可读性。
只依赖 Pillow（requirements 已有），不需要任何额外依赖。

返回值给 media.overlay_text_images 直接消费：
    [{"png": Path, "x": int, "y": int, "start": float, "end": float}, ...]
"""
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

from ..config import settings


def _rgba(color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    r, g, b = ImageColor.getrgb(color)
    return (r, g, b, alpha)


def _stroke_width(font_px: int) -> int:
    """0=按字号自动取描边宽度（约 1/16 字号，至少 1px）；>0=固定像素。"""
    if settings.overlay_stroke_width and settings.overlay_stroke_width > 0:
        return int(settings.overlay_stroke_width)
    return max(1, font_px // 16)


def _line_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, stroke: int) -> int:
    if not text:
        return 0
    box = draw.textbbox((0, 0), text, font=font, stroke_width=stroke)
    return box[2] - box[0]


def _wrap(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_w: int,
    stroke: int,
) -> list[str]:
    """按字符贪心换行（兼容韩文/中文无空格场景），同时保留显式换行符。"""
    out: list[str] = []
    for para in text.split("\n"):
        if para == "":
            out.append("")
            continue
        cur = ""
        for ch in para:
            trial = cur + ch
            if _line_width(draw, trial, font, stroke) <= max_w or not cur:
                cur = trial
            else:
                out.append(cur)
                cur = ch
        out.append(cur)
    return out


def _fit(
    scratch: ImageDraw.ImageDraw,
    text: str,
    box_w: int,
    box_h: int,
    font_path: str,
) -> tuple[ImageFont.FreeTypeFont, list[str], int, int]:
    """找到能放进 (box_w, box_h) 的最大字号。返回 (font, lines, stroke, line_height)。"""
    max_size = max(settings.overlay_min_font_px, settings.overlay_max_font_px)
    min_size = max(1, settings.overlay_min_font_px)

    chosen = None
    for size in range(max_size, min_size - 1, -1):
        try:
            font = ImageFont.truetype(font_path, size)
        except Exception as e:
            raise RuntimeError(
                f"无法加载韩文字体 font_path={font_path!r}（来自按次选择或 OVERLAY_FONT_PATH）：{e}"
            )
        stroke = _stroke_width(size)
        lines = _wrap(scratch, text, font, box_w, stroke)
        ascent, descent = font.getmetrics()
        line_h = ascent + descent + 2 * stroke
        total_h = line_h * len(lines)
        max_w = max((_line_width(scratch, ln, font, stroke) for ln in lines), default=0)
        if max_w <= box_w and total_h <= box_h:
            chosen = (font, lines, stroke, line_h)
            break

    if chosen is None:
        # 连最小字号也放不下：用最小字号强行渲染（可能略溢出，但保证有内容）
        font = ImageFont.truetype(font_path, min_size)
        stroke = _stroke_width(min_size)
        lines = _wrap(scratch, text, font, box_w, stroke)
        ascent, descent = font.getmetrics()
        line_h = ascent + descent + 2 * stroke
        chosen = (font, lines, stroke, line_h)
    return chosen


def _render_one(text: str, box_w: int, box_h: int, out_png: Path, font_path: str, style: str | None = None) -> None:
    box_w = max(1, int(box_w))
    box_h = max(1, int(box_h))
    style = (style or settings.overlay_style or "fused").lower()
    fused = style == "fused"

    scratch = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    font, lines, stroke, line_h = _fit(scratch, text, box_w, box_h, font_path)
    if fused:
        stroke = 0

    img = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if not fused and settings.overlay_bg_opacity and settings.overlay_bg_opacity > 0:
        alpha = int(max(0.0, min(1.0, settings.overlay_bg_opacity)) * 255)
        draw.rectangle([0, 0, box_w, box_h], fill=_rgba(settings.overlay_bg_color, alpha))

    text_color = "#FFFFFF" if fused else settings.overlay_text_color
    stroke_fill = settings.overlay_stroke_color if not fused else None

    total_h = line_h * len(lines)
    y = max(0, (box_h - total_h) // 2)
    for ln in lines:
        w = _line_width(draw, ln, font, stroke)
        x = max(0, (box_w - w) // 2)
        kwargs: dict = {
            "font": font,
            "fill": text_color,
        }
        if stroke > 0:
            kwargs["stroke_width"] = stroke
            kwargs["stroke_fill"] = stroke_fill
        draw.text((x, y), ln, **kwargs)
        y += line_h

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_png))


def render_overlays(
    segments: list[dict],
    video_w: int,
    video_h: int,
    out_dir: Path,
    font_path: str | None = None,
    overlay_style: str | None = None,
) -> list[dict]:
    """为每个待替换片段渲染译文 PNG，返回贴图位置/时间信息。

    segments: 元素需含 id, target_text, bbox([x,y,w,h] 归一化), start, end。
    bbox→像素与 erase.bbox_to_region 保持同一套换算（这里不外扩 pad，贴图按原文框大小定位）。
    font_path: 译文字体路径（按次覆盖）；省略时回退 settings.overlay_font_path。
    overlay_style: flat | fused（按次覆盖）；省略时回退 settings.overlay_style。
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    font_path = font_path or settings.overlay_font_path
    style = overlay_style or settings.overlay_style

    placements: list[dict] = []
    for idx, s in enumerate(segments):
        text = (s.get("target_text") or "").strip()
        bbox = s.get("bbox")
        if not text or not bbox or len(bbox) != 4:
            continue
        x, y, w, h = bbox
        px = int(round(x * video_w))
        py = int(round(y * video_h))
        bw = int(round(w * video_w))
        bh = int(round(h * video_h))
        if bw <= 0 or bh <= 0:
            continue

        seg_id = s.get("id") or idx
        out_png = out_dir / f"overlay_{idx:03d}_{seg_id}.png"
        _render_one(text, bw, bh, out_png, font_path, style=style)
        placements.append({
            "png": out_png,
            "x": px,
            "y": py,
            "start": float(s.get("start", 0.0)),
            "end": float(s.get("end", 0.0)),
        })
    return placements
