"""OpenAI 客户端（可选备用供应商）。

延迟导入 openai，缺少 openai 包或 Key 时也不会在 import 阶段报错。
"""
import json
from functools import lru_cache
from typing import Any

from ..config import settings


@lru_cache(maxsize=1)
def client():
    if not settings.openai_api_key:
        raise RuntimeError(
            "未配置 OPENAI_API_KEY，请在 backend/.env 中填写后重启服务。"
        )
    from openai import OpenAI

    kwargs: dict[str, Any] = {"api_key": settings.openai_api_key}
    if settings.openai_base_url:
        kwargs["base_url"] = settings.openai_base_url
    return OpenAI(**kwargs)


def generate_json(prompt: str, temperature: float = 0.3) -> dict[str, Any]:
    """用 chat.completions 强制 JSON 输出并解析。"""
    resp = client().chat.completions.create(
        model=settings.translate_model,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        temperature=temperature,
    )
    raw = resp.choices[0].message.content or "{}"
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}
