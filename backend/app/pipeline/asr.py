"""口播识别：把音频转成带时间轴的文本片段。

按 ASR_PROVIDER 选择本地 faster-whisper（默认）或 OpenAI Whisper。
返回 [{type:"voiceover", source_text, start, end}]。
"""
from pathlib import Path

from ..config import settings


def transcribe(audio_path: Path) -> list[dict]:
    provider = (settings.asr_provider or "faster_whisper").lower()
    if provider == "faster_whisper":
        from ..providers import asr_faster_whisper as impl
    elif provider == "openai":
        from ..providers import asr_openai as impl
    else:
        raise RuntimeError(f"未知 ASR_PROVIDER: {settings.asr_provider}")
    return impl.transcribe(audio_path)
