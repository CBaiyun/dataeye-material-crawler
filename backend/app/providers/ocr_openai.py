"""备选 OCR：OpenAI gpt-4o 视觉（需 key）。按九宫格给位置，不返回精确 bbox。"""
import base64
import json
from pathlib import Path

from ..config import settings
from .openai_client import client

BATCH = 5

_SYSTEM = (
    "你是视频画面文字提取器。给你若干视频帧，请逐帧识别画面中出现的所有可读文字"
    "（按钮、标签、角标、标题、字幕等），忽略 logo 里难以阅读的艺术字。"
    "对每条文字给出：text（原样文字）、position（九宫格之一："
    "top-left/top-center/top-right/middle-left/middle-center/middle-right/"
    "bottom-left/bottom-center/bottom-right）。"
    "只输出 JSON，格式：{\"frames\":[{\"index\":<帧序号>,\"items\":[{\"text\":\"..\",\"position\":\"..\"}]}]}"
)


def _data_uri(path: Path) -> str:
    b = path.read_bytes()
    return "data:image/jpeg;base64," + base64.b64encode(b).decode()


def _ocr_batch(frames: list[tuple[int, float, Path]]) -> dict[int, list[dict]]:
    content = [{"type": "text", "text": "以下是若干视频帧，帧序号已标注。"}]
    for idx, _ts, path in frames:
        content.append({"type": "text", "text": f"FRAME {idx}:"})
        content.append({"type": "image_url", "image_url": {"url": _data_uri(path), "detail": "low"}})

    resp = client().chat.completions.create(
        model=settings.vision_model,
        messages=[
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": content},
        ],
        response_format={"type": "json_object"},
        temperature=0,
    )
    raw = resp.choices[0].message.content or "{}"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    out: dict[int, list[dict]] = {}
    for fr in data.get("frames", []):
        try:
            out[int(fr["index"])] = fr.get("items", []) or []
        except (KeyError, ValueError, TypeError):
            continue
    return out


def detect(frames: list[tuple[float, Path]]) -> list[dict]:
    indexed = [(i, ts, path) for i, (ts, path) in enumerate(frames)]
    out: list[dict] = []
    for i in range(0, len(indexed), BATCH):
        batch = indexed[i:i + BATCH]
        try:
            results = _ocr_batch(batch)
        except Exception:
            results = {}
        for idx, ts, _ in batch:
            for item in results.get(idx, []):
                text = (item.get("text") or "").strip()
                if not text:
                    continue
                out.append({
                    "ts": ts,
                    "text": text,
                    "position": item.get("position", "middle-center"),
                    "bbox": None,
                })
    return out
