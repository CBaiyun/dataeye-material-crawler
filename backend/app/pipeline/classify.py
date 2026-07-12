"""把 OCR 文字事件细分为 UI / 字幕。

依据：位置（字幕多在底部）、时长、是否像完整句子、是否与口播语音重叠。
优先用 LLM 批量判断（后端同 TRANSLATE_PROVIDER），失败时退回启发式规则。
"""
import json


def _heuristic(event: dict, voiceover: list[dict]) -> str:
    pos = event.get("position", "")
    text = event.get("source_text", "")
    is_bottom = pos.startswith("bottom")
    looks_sentence = len(text) >= 6 or any(p in text for p in "，。,.!?！？")
    overlaps_speech = any(
        not (event["end"] < v["start"] or event["start"] > v["end"])
        for v in voiceover
    )
    if is_bottom and (looks_sentence or overlaps_speech):
        return "subtitle"
    return "ui"


def classify_ocr_events(events: list[dict], voiceover: list[dict]) -> list[dict]:
    if not events:
        return events

    # 先给每条算一个启发式默认值
    for e in events:
        e["type"] = _heuristic(e, voiceover)

    # 再用 LLM 复核（可选增强；失败则保留启发式结果）
    try:
        from ..providers.llm import complete_json

        payload = [
            {
                "i": i,
                "text": e["source_text"],
                "position": e.get("position", ""),
                "duration": round(e["end"] - e["start"], 2),
            }
            for i, e in enumerate(events)
        ]
        prompt = (
            "下面是从视频画面里识别出的文字条目。请把每条判定为 "
            "\"ui\"（界面元素：按钮、标签、角标、菜单、价格、短词等）或 "
            "\"subtitle\"（与口播对应的整句字幕，通常在底部）。\n"
            "只输出 JSON：{\"labels\":[{\"i\":0,\"type\":\"ui|subtitle\"}]}\n\n"
            + json.dumps(payload, ensure_ascii=False)
        )
        data = complete_json(prompt, temperature=0)
        for label in data.get("labels", []):
            i = int(label.get("i", -1))
            t = label.get("type")
            if 0 <= i < len(events) and t in ("ui", "subtitle"):
                events[i]["type"] = t
    except Exception:
        pass  # LLM 失败就用启发式结果

    return events
