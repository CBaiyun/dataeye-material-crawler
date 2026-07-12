"""Gemini 原生 TTS：用 Google google-genai SDK 的 generateContent + AUDIO 模态合成语音。

复用与翻译/分类相同的 GEMINI_API_KEY（无需额外 Key）。模型默认 gemini-2.5-flash-preview-tts，
音色默认 "Kore"（30 个预置音色之一，支持 70+ 语言，含韩语）。

输出是「无头」的原始 PCM（LINEAR16，24kHz，16-bit，单声道），从
candidates[0].content.parts[0].inline_data.data 取出，base64 解码后用标准 `wave`
模块包上正确的 WAV 头写入 out_stem.with_suffix(".wav") 并返回该路径。
后续的「按原时长变速对齐 + 统一转 wav」由 pipeline/tts.py 处理（与其它 provider 一致）。

注意：走 Gemini 在线服务，必须联网；该 TTS 模型为 preview，受配额/速率限制。
google-genai 包做惰性导入，应用启动不强依赖该包/Key。
"""
import base64
import wave
from pathlib import Path

from ..config import settings

# 单段语音合成的重试次数
_RETRIES = 3

# Gemini 原生 TTS 固定输出参数（LINEAR16 / 24kHz / 16-bit / mono）
_SAMPLE_RATE = 24000
_SAMPLE_WIDTH = 2  # 16-bit = 2 bytes
_CHANNELS = 1


def _extract_pcm(resp) -> bytes:
    """从 generate_content 响应里取出音频字节。

    google-genai 通常已把 inline_data.data 解码为 bytes；个别情况下为 base64 str，
    这里两种都兼容（str → base64 解码）。
    """
    candidates = getattr(resp, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline = getattr(part, "inline_data", None)
            data = getattr(inline, "data", None) if inline is not None else None
            if not data:
                continue
            if isinstance(data, str):
                return base64.b64decode(data)
            return bytes(data)
    raise RuntimeError("Gemini TTS 未返回音频数据（candidates/parts/inline_data 为空）")


def _write_wav(pcm: bytes, out_path: Path) -> None:
    """把无头 PCM 写成合法 WAV（24kHz / 16-bit / mono）。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(_CHANNELS)
        wf.setsampwidth(_SAMPLE_WIDTH)
        wf.setframerate(_SAMPLE_RATE)
        wf.writeframes(pcm)


def synthesize(text: str, out_stem: Path) -> Path:
    if not (settings.gemini_api_key or "").strip():
        raise RuntimeError(
            "未配置 GEMINI_API_KEY。Gemini TTS 复用翻译用的 GEMINI_API_KEY，"
            "请在 backend/.env 中设置后重启服务。"
        )

    out_path = out_stem.with_suffix(".wav")
    last_err: Exception | None = None
    for attempt in range(1, _RETRIES + 1):
        try:
            # 复用 gemini_client 的 client 创建模式（惰性导入、缺 Key 抛 RuntimeError）。
            from .gemini_client import client
            from google.genai import types

            cfg = types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(
                            voice_name=settings.gemini_tts_voice,
                        )
                    )
                ),
            )
            resp = client().models.generate_content(
                model=settings.gemini_tts_model,
                contents=text,
                config=cfg,
            )
            pcm = _extract_pcm(resp)
            if not pcm:
                raise RuntimeError("Gemini TTS 返回空音频")
            _write_wav(pcm, out_path)
            if out_path.exists() and out_path.stat().st_size > 0:
                return out_path
            raise RuntimeError("Gemini TTS 写出的 WAV 为空文件")
        except Exception as e:  # 含网络错误 / 鉴权错误 / 配额错误 / SDK 版本不兼容
            last_err = e
            print(
                f"[TTS][gemini] 第 {attempt}/{_RETRIES} 次失败: {type(e).__name__}: {e}",
                flush=True,
            )
    raise RuntimeError(
        f"Gemini TTS 合成失败（已重试 {_RETRIES} 次）：{type(last_err).__name__}: {last_err}。"
        f"请检查 GEMINI_API_KEY、GEMINI_TTS_MODEL({settings.gemini_tts_model})/"
        f"GEMINI_TTS_VOICE({settings.gemini_tts_voice}) 是否有效，以及该 TTS 预览模型的配额。"
    )
