"""画面文字识别 + 按内容聚合成带时间区间的文字事件。

按 OCR_PROVIDER 选择本地 rapidocr（默认）/ paddleocr / openai。
各 provider 提供 detect(frames) -> [{ts, text, position, bbox}]，
本模块把同一段文字的多帧检测聚合成一个带时间区间的事件，并带上 bbox（归一化）。
Phase 1 不做画面替换，bbox 主要供排序/Phase 2 使用，position 供分类启发式使用。
"""
from collections import defaultdict
from pathlib import Path

from ..config import settings

MAX_FRAMES = 120  # 成本/时间上限


def _provider():
    p = (settings.ocr_provider or "rapidocr").lower()
    if p == "rapidocr":
        from ..providers import ocr_rapidocr as impl
    elif p == "paddleocr":
        from ..providers import ocr_paddle as impl
    elif p == "openai":
        from ..providers import ocr_openai as impl
    else:
        raise RuntimeError(f"未知 OCR_PROVIDER: {settings.ocr_provider}")
    return impl


def _avg_bbox(bboxes: list[list[float]]) -> list[float] | None:
    bboxes = [b for b in bboxes if b and len(b) == 4]
    if not bboxes:
        return None
    n = len(bboxes)
    return [round(sum(b[i] for b in bboxes) / n, 4) for i in range(4)]


def detect_screen_text(frames: list[tuple[float, Path]]) -> list[dict]:
    if not frames:
        return []
    if len(frames) > MAX_FRAMES:
        step = len(frames) / MAX_FRAMES
        frames = [frames[int(i * step)] for i in range(MAX_FRAMES)]

    interval = settings.ocr_frame_interval

    try:
        detections = _provider().detect(frames)
    except Exception:
        detections = []

    # text -> {times, positions, bboxes}
    agg: dict[str, dict] = defaultdict(lambda: {"times": [], "positions": [], "bboxes": []})
    for d in detections:
        text = (d.get("text") or "").strip()
        if not text:
            continue
        agg[text]["times"].append(float(d.get("ts", 0.0)))
        agg[text]["positions"].append(d.get("position") or "middle-center")
        if d.get("bbox"):
            agg[text]["bboxes"].append(d["bbox"])

    events = []
    for text, info in agg.items():
        times = sorted(info["times"])
        if not times:
            continue
        start = times[0]
        end = times[-1] + interval
        positions = info["positions"]
        position = max(set(positions), key=positions.count) if positions else "middle-center"
        events.append({
            "type": "ui",  # 初始默认 ui，后续 classify 再细分 ui/subtitle
            "source_text": text,
            "start": round(start, 2),
            "end": round(end, 2),
            "position": position,
            "bbox": _avg_bbox(info["bboxes"]),
        })
    events.sort(key=lambda e: e["start"])
    return events
