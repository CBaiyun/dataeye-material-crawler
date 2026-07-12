"""口播配音：逐段生成目标语言语音，并按原片段时长做变速对齐。

按 TTS_PROVIDER 选择 elevenlabs（默认，高质量多语种，需 Key）/ edge-tts（免 Key）/
gemini（复用 GEMINI_API_KEY 的原生 TTS）/ OpenAI TTS。
各 provider 提供 synthesize(text, out_stem) -> 产出音频文件（edge/elevenlabs 为 mp3 / openai/gemini 为 wav）。
本模块统一把产物按原时长 atempo 变速并转码为 wav，供后续合轨。
"""
from pathlib import Path

from ..config import settings
from ..media import audio_duration, change_audio_tempo

# 变速安全区间，超出会明显失真，超出则不强行贴合（让人工改短译文）
MIN_FACTOR = 0.6
MAX_FACTOR = 1.8


def _provider(provider_name: str | None = None):
    """按 provider_name（按次覆盖）或 settings.tts_provider（默认）选择 TTS 实现模块。

    provider_name 为 None/空时回退到 settings.tts_provider；不修改全局 settings，
    以避免并发生成任务相互污染。
    """
    p = (provider_name or settings.tts_provider or "edge").lower()
    if p == "edge":
        from ..providers import tts_edge as impl
    elif p == "elevenlabs":
        from ..providers import tts_elevenlabs as impl
    elif p == "openai":
        from ..providers import tts_openai as impl
    elif p == "gemini":
        from ..providers import tts_gemini as impl
    else:
        raise RuntimeError(f"未知 TTS_PROVIDER: {p}")
    return impl


def synth_voiceover(
    segments: list[dict],
    work_dir: Path,
    *,
    cancel_event=None,
    provider_name: str | None = None,
) -> list[dict]:
    """为每个 voiceover 片段生成音频，回填 tts_path。segments 含 id/target_text/start/end/skip。

    cancel_event：可选 threading.Event；逐段循环开头检查，置位时抛 GenerationCancelled，
    使长队列配音可在「一段之间」被用户终止。
    provider_name：可选的 TTS provider 按次覆盖；None 时回退 settings.tts_provider（不改全局 settings）。
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    provider = _provider(provider_name)
    active_provider = (provider_name or settings.tts_provider or "edge").lower()

    todo = [s for s in segments if s.get("type") == "voiceover" and not s.get("skip")
            and (s.get("target_text") or "").strip()]
    total = len(todo)
    print(f"[TTS] 共需配音 {total} 段，provider={active_provider}", flush=True)

    done = 0
    for seg in segments:
        if cancel_event is not None and cancel_event.is_set():
            from .runner import GenerationCancelled
            raise GenerationCancelled()
        if seg.get("type") != "voiceover":
            continue
        if seg.get("skip"):
            continue
        text = (seg.get("target_text") or "").strip()
        if not text:
            continue

        done += 1
        print(f"[TTS] {done}/{total} seg={seg['id']} 字数={len(text)} ...", flush=True)
        raw = provider.synthesize(text, work_dir / f"{seg['id']}_raw")
        target_dur = float(seg.get("end", 0)) - float(seg.get("start", 0))
        raw_dur = audio_duration(raw)
        final = work_dir / f"{seg['id']}.wav"

        factor = 1.0
        if target_dur > 0.3 and raw_dur > 0.3:
            factor = raw_dur / target_dur  # >1 表示太长需加速
            factor = max(MIN_FACTOR, min(factor, MAX_FACTOR))

        # 统一走 atempo：既完成变速对齐，又把 mp3 等统一转码为 wav
        change_audio_tempo(raw, final, factor)
        seg["tts_path"] = str(final)

    return segments
