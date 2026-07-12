"""本地 TTS：edge-tts 微软在线神经语音（免 Key）。

edge-tts 输出 mp3；本函数把语音保存到 out_stem.mp3 并返回该路径。
后续的"按原时长变速对齐 + 统一转 wav"由 pipeline/tts.py 处理。

注意：edge-tts 走微软在线服务，必须联网。这里加了超时与重试，
避免网络不通时 communicate.save() 无限期挂住导致"卡在生成配音"。
"""
import asyncio
from pathlib import Path

from ..config import settings

# 单段语音合成的网络超时（秒）与重试次数
_TIMEOUT_S = 45.0
_RETRIES = 3


async def _save(text: str, voice: str, out_path: Path) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text, voice)
    await asyncio.wait_for(communicate.save(str(out_path)), timeout=_TIMEOUT_S)


def synthesize(text: str, out_stem: Path) -> Path:
    out_path = out_stem.with_suffix(".mp3")
    voice = settings.edge_tts_voice
    last_err: Exception | None = None
    for attempt in range(1, _RETRIES + 1):
        try:
            asyncio.run(_save(text, voice, out_path))
            if out_path.exists() and out_path.stat().st_size > 0:
                return out_path
            raise RuntimeError("edge-tts 未返回音频（空文件）")
        except Exception as e:  # 含 TimeoutError / 网络错误 / NoAudioReceived
            last_err = e
            print(f"[TTS][edge] 第 {attempt}/{_RETRIES} 次失败: {type(e).__name__}: {e}", flush=True)
    raise RuntimeError(
        f"edge-tts 合成失败（已重试 {_RETRIES} 次）：{type(last_err).__name__}: {last_err}。"
        f"请检查能否联网访问微软语音服务（speech.platform.bing.com）。"
    )
