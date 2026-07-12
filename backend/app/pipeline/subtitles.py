"""根据字幕片段生成 SRT 文件，供烧录。"""
from pathlib import Path


def _ts(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    if ms == 1000:
        ms = 0
        s += 1
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt(segments: list[dict], out_path: Path) -> Path | None:
    subs = [
        s for s in segments
        if s.get("type") == "subtitle"
        and not s.get("skip")
        and (s.get("target_text") or "").strip()
        and float(s.get("end", 0)) > float(s.get("start", 0))
    ]
    subs.sort(key=lambda s: s["start"])
    if not subs:
        return None

    lines = []
    for i, s in enumerate(subs, start=1):
        lines.append(str(i))
        lines.append(f"{_ts(s['start'])} --> {_ts(s['end'])}")
        lines.append(s["target_text"].strip())
        lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path
