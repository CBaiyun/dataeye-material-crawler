"""备选本地 OCR：PaddleOCR（需 pip install paddleocr paddlepaddle）。

注意：paddlepaddle 在 Windows 上安装较易出问题，默认改用 rapidocr。
本模块保留作为可选项（OCR_PROVIDER=paddleocr）。返回结构与 ocr_rapidocr.detect 一致。
"""
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _engine():
    from paddleocr import PaddleOCR
    return PaddleOCR(use_angle_cls=True, lang="ch", show_log=False)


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


def _img_size(path: Path) -> tuple[int, int]:
    from PIL import Image
    with Image.open(path) as im:
        return im.size


def detect(frames: list[tuple[float, Path]]) -> list[dict]:
    engine = _engine()
    out: list[dict] = []
    for ts, path in frames:
        try:
            result = engine.ocr(str(path), cls=True)
        except Exception:
            continue
        if not result:
            continue
        try:
            w, h = _img_size(path)
        except Exception:
            w, h = 1920, 1080
        # PaddleOCR 返回 [page0]，page0 = [[box, (text, score)], ...]
        page = result[0] if result and isinstance(result[0], list) else result
        for line in page or []:
            try:
                box = line[0]
                text, score = line[1][0], float(line[1][1])
            except (IndexError, TypeError, ValueError):
                continue
            text = (text or "").strip()
            if not text or score < 0.5:
                continue
            try:
                position, bbox = _box_to_pos(box, w, h)
            except Exception:
                position, bbox = "middle-center", None
            out.append({"ts": ts, "text": text, "position": position, "bbox": bbox})
    return out
