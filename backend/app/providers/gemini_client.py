"""Google Gemini 客户端（官方 google-genai SDK）。

仅在翻译/分类实际运行时才要求 GEMINI_API_KEY，导入本模块不会报错。
"""
import json
from functools import lru_cache
from typing import Any

from ..config import settings


@lru_cache(maxsize=1)
def client():
    if not settings.gemini_api_key:
        raise RuntimeError(
            "未配置 GEMINI_API_KEY，请在 backend/.env 中填写后重启服务。"
            "（申请：https://aistudio.google.com/apikey）"
        )
    # 延迟导入，缺 Key 时也能正常 import 本模块
    from google import genai

    return genai.Client(api_key=settings.gemini_api_key)


def generate_json(prompt: str, temperature: float = 0.3) -> dict[str, Any]:
    """调用 Gemini 生成，强制 JSON 输出并解析为 dict。"""
    from google.genai import types

    cfg = types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=temperature,
    )
    resp = client().models.generate_content(
        model=settings.gemini_model,
        contents=prompt,
        config=cfg,
    )
    raw = (resp.text or "").strip()
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # 个别情况下模型会用 ```json 包裹，做一次兜底清洗
        cleaned = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            return {}
