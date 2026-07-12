"""本地 OCR：rapidocr-onnxruntime（纯 onnxruntime，免 key，Windows 安装可靠，模型随包内置）。

返回每条检测：{ts, text, position(九宫格), bbox([x,y,w,h] 归一化)}，
时间区间聚合由 pipeline/ocr.py 统一完成。
"""
from functools import lru_cache
from pathlib import Path

MIN_SCORE = 0.5


@lru_cache(maxsize=1)
def _engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR()


def _img_size(path: Path) -> tuple[int, int]:
    from PIL import Image
    with Image.open(path) as im:
        return im.size  # (W, H)


def _normalize(raw) -> list[tuple[list, str, float]]:
    """把不同版本 rapidocr 的返回值统一成 [(box, text, score), ...]。"""
    # 新版本可能返回带属性的对象
    boxes = getattr(raw, "boxes", None)
    txts = getattr(raw, "txts", None)
    scores = getattr(raw, "scores", None)
    if boxes is not None and txts is not None:
        out = []
        for i, txt in enumerate(txts):
            box = boxes[i] if i < len(boxes) else []
            score = scores[i] if (scores is not None and i < len(scores)) else 1.0
            out.append((box, txt, float(score)))
        return out
    # 旧版本：list[[box, text, score]]
    out = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            try:
                box, text, score = item[0], item[1], item[2]
                out.append((box, text, float(score)))
            except (IndexError, TypeError, ValueError):
                continue
    return out


def _box_to_pos(box, w: int, h: int) -> tuple[str, list[float]]:
    xs = [p[0] for p in box]
    ys = [p[1] for p in box]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    w = max(w, 1)
    h = max(h, 1)
    cx = ((x0 + x1) / 2) / w
    cy = ((y0 + y1) / 2) / h
    col = "left" if cx < 1 / 3 else ("center" if cx < 2 / 3 else "right")
    row = "top" if cy < 1 / 3 else ("middle" if cy < 2 / 3 else "bottom")
    bbox = [
        round(x0 / w, 4), round(y0 / h, 4),
        round((x1 - x0) / w, 4), round((y1 - y0) / h, 4),
    ]
    return f"{row}-{col}", bbox


def detect(frames: list[tuple[float, Path]]) -> list[dict]:
    engine = _engine()
    out: list[dict] = []
    for ts, path in frames:
        try:
            result, _elapse = engine(str(path))
        except Exception:
            try:
                result = engine(str(path))
            except Exception:
                continue
        if not result:
            continue
        try:
            w, h = _img_size(path)
        except Exception:
            w, h = 1920, 1080
        for box, text, score in _normalize(result):
            text = (text or "").strip()
            if not text or score < MIN_SCORE or not box:
                continue
            try:
                position, bbox = _box_to_pos(box, w, h)
            except Exception:
                position, bbox = "middle-center", None
            out.append({"ts": ts, "text": text, "position": position, "bbox": bbox})
    return out
