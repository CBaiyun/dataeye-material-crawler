"""备选配音：OpenAI TTS（需 key）。synthesize(text, out_stem) -> 实际产出文件(wav)。"""
from pathlib import Path

from ..config import settings
from .openai_client import client


def synthesize(text: str, out_stem: Path) -> Path:
    out_path = out_stem.with_suffix(".wav")
    with client().audio.speech.with_streaming_response.create(
        model=settings.tts_model,
        voice=settings.tts_voice,
        input=text,
        response_format="wav",
    ) as resp:
        resp.stream_to_file(str(out_path))
    return out_path
