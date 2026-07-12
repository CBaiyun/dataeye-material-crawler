"""本地 ASR：faster-whisper（免 key）。首次运行自动下载模型权重。"""
from functools import lru_cache
from pathlib import Path

from ..config import settings


@lru_cache(maxsize=2)
def _model(name: str, device: str, compute_type: str):
    from faster_whisper import WhisperModel
    return WhisperModel(name, device=device, compute_type=compute_type)


def transcribe(audio_path: Path) -> list[dict]:
    model = _model(
        settings.faster_whisper_model,
        settings.faster_whisper_device,
        settings.faster_whisper_compute_type,
    )
    seg_iter, _info = model.transcribe(
        str(audio_path),
        language=settings.source_lang or None,
        vad_filter=True,
    )

    segments: list[dict] = []
    for seg in seg_iter:
        text = (seg.text or "").strip()
        if not text:
            continue
        segments.append({
            "type": "voiceover",
            "source_text": text,
            "start": float(seg.start or 0.0),
            "end": float(seg.end or 0.0),
        })
    return segments
