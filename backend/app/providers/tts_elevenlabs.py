"""ElevenLabs TTS：在线高质量多语种配音（需 Key，支持韩语）。

ElevenLabs 输出 mp3；本函数把语音保存到 out_stem.mp3 并返回该路径。
后续的"按原时长变速对齐 + 统一转 wav"由 pipeline/tts.py 处理（与 edge 一致）。

注意：走 ElevenLabs 在线服务，必须联网且需要 ELEVENLABS_API_KEY。
这里加了重试与产物校验，避免瞬时网络错误直接失败。
elevenlabs 包做惰性导入，应用启动不强依赖该包/Key。
"""
from pathlib import Path

from ..config import settings

# 单段语音合成的重试次数
_RETRIES = 3


def synthesize(text: str, out_stem: Path) -> Path:
    if not (settings.elevenlabs_api_key or "").strip():
        raise RuntimeError(
            "未配置 ElevenLabs API Key。请在 backend/.env 中设置 ELEVENLABS_API_KEY。"
        )

    out_path = out_stem.with_suffix(".mp3")
    last_err: Exception | None = None
    for attempt in range(1, _RETRIES + 1):
        try:
            from elevenlabs.client import ElevenLabs

            client = ElevenLabs(api_key=settings.elevenlabs_api_key)
            audio = client.text_to_speech.convert(
                voice_id=settings.elevenlabs_voice_id,
                model_id=settings.elevenlabs_model,
                text=text,
                output_format="mp3_44100_128",
            )
            # convert() 返回字节块的可迭代对象，逐块写入文件
            with open(out_path, "wb") as f:
                for chunk in audio:
                    if chunk:
                        f.write(chunk)

            if out_path.exists() and out_path.stat().st_size > 0:
                return out_path
            raise RuntimeError("ElevenLabs 未返回音频（空文件）")
        except Exception as e:  # 含网络错误 / 鉴权错误 / 配额错误
            last_err = e
            print(
                f"[TTS][elevenlabs] 第 {attempt}/{_RETRIES} 次失败: {type(e).__name__}: {e}",
                flush=True,
            )
    raise RuntimeError(
        f"ElevenLabs 合成失败（已重试 {_RETRIES} 次）：{type(last_err).__name__}: {last_err}。"
        f"请检查 ELEVENLABS_API_KEY、voice_id/model 是否正确，以及网络是否可访问 api.elevenlabs.io。"
    )
