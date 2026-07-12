"""文本 LLM 统一入口：按 TRANSLATE_PROVIDER 选择 gemini / openai。

翻译与分类共用，prompt 构造留在 pipeline 层，这里只负责"给 prompt 拿 JSON"。
"""
from typing import Any

from ..config import settings


def complete_json(prompt: str, temperature: float = 0.3) -> dict[str, Any]:
    provider = (settings.translate_provider or "gemini").lower()
    if provider == "gemini":
        from . import gemini_client

        return gemini_client.generate_json(prompt, temperature=temperature)
    if provider == "openai":
        from . import openai_client

        return openai_client.generate_json(prompt, temperature=temperature)
    raise RuntimeError(f"未知 TRANSLATE_PROVIDER: {settings.translate_provider}")
