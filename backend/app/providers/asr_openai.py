"""备选 ASR：OpenAI Whisper（需 key）。"""
from pathlib import Path

from ..config import settings
from .openai_client import client


def transcribe(audio_path: Path) -> list[dict]:
    kwargs = dict(
        model=settings.asr_model,
        response_format="verbose_json",
        timestamp_granularities=["segment"],
    )
    if settings.source_lang:
        kwargs["language"] = settings.source_lang

    with open(audio_path, "rb") as f:
        resp = client().audio.transcriptions.create(file=f, **kwargs)

    segments = []
    raw_segments = getattr(resp, "segments", None) or []
    for seg in raw_segments:
        text = (getattr(seg, "text", "") or "").strip()
        if not text:
            continue
        segments.append({
            "type": "voiceover",
            "source_text": text,
            "start": float(getattr(seg, "start", 0.0)),
            "end": float(getattr(seg, "end", 0.0)),
        })

    if not segments:
        text = (getattr(resp, "text", "") or "").strip()
        if text:
            segments.append({
                "type": "voiceover",
                "source_text": text,
                "start": 0.0,
                "end": 0.0,
            })
    return segments
