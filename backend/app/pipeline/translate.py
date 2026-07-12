"""批量翻译。按类型给不同指引，做地道的广告本地化。

LLM 后端由 TRANSLATE_PROVIDER 决定（gemini 默认 / openai），prompt 与分组逻辑不变。
"""
import json

from ..config import LANG_NAMES
from ..providers.llm import complete_json

_TYPE_HINT = {
    "voiceover": "这是广告口播旁白，要口语、顺口、有感染力，长度尽量接近原文以便配音对齐。",
    "subtitle": "这是视频字幕，简洁、完整、易读。",
    "ui": "这是界面文字（按钮/标签/角标），要短、符合该语言 App 习惯用词。",
}


def translate_segments(segments: list[dict], target_lang: str) -> list[dict]:
    if not segments:
        return segments
    lang_name = LANG_NAMES.get(target_lang, target_lang)

    # 按类型分组，分别翻译以便带上下文
    by_type: dict[str, list[int]] = {}
    for i, s in enumerate(segments):
        by_type.setdefault(s["type"], []).append(i)

    for stype, idxs in by_type.items():
        hint = _TYPE_HINT.get(stype, "")
        items = [{"i": i, "text": segments[i]["source_text"]} for i in idxs]
        prompt = (
            f"请把以下文本翻译成{lang_name}。{hint}\n"
            "保留语气和营销意图，不要逐字直译。仅输出 JSON："
            "{\"items\":[{\"i\":0,\"text\":\"译文\"}]}\n\n"
            + json.dumps(items, ensure_ascii=False)
        )
        data = complete_json(prompt, temperature=0.3)
        result = {int(it["i"]): it.get("text", "") for it in data.get("items", [])}
        for i in idxs:
            segments[i]["target_text"] = result.get(i, "")

    return segments
