"""ElevenLabs Dubbing：把整段视频的口播本地化，保留原说话人音色 + 背景音乐/音效。

与逐段 TTS（pipeline/tts.py，逐段合成再变速贴合）不同，这里把整条视频交给
ElevenLabs Dubbing 服务：它内部完成 说话人分离 → ASR → 翻译 → 语音合成（克隆原音色）
→ 重新对齐时间轴，并默认保留背景音乐与音效（drop_background_audio=False）。

产物是「配音后的音频或视频文件」（流式 mp3/mp4）。本模块把它落到临时文件后，
统一用 ffmpeg 提取出音频（out_audio），供 runner 把它合到**原始视频**上 + 烧录画面字幕。
因此即使 Dubbing 输出带水印（watermark），最终成品也不含水印——我们只取它的音轨，
画面仍用原始干净视频。开启 watermark 可降低额度消耗，是默认推荐设置。

注意：
- 走 ElevenLabs 在线服务，必须联网且需要 ELEVENLABS_API_KEY；
- 文件级（尤其是视频音轨）配音通常要求 Creator 及以上付费套餐，且按时长消耗额度；
- elevenlabs 包做惰性导入，应用启动不强依赖该包/Key；
- 韩语等目标语言用 iso639-1 代码（韩语 = "ko"）。
"""
import time
from pathlib import Path

from ..config import settings
from ..media import extract_audio_track

# 创建配音任务的重试次数（仅针对创建阶段的瞬时网络/鉴权抖动）
_CREATE_RETRIES = 3

# 轮询时认为任务已完成 / 失败的状态值
_DONE_STATUS = "dubbed"
_FAIL_STATUS = {"failed", "error", "dubbing_failed"}


def _build_manual_csv(reviewed_segments: list[dict], csv_path: Path) -> Path | None:
    """把校对后的口播片段写成 ElevenLabs Dubbing 的 manual CSV。

    官方 CSV 表头固定为：speaker,start_time,end_time,transcription,translation。
    时间用「秒」格式（如 0.10000）。manual 模式为实验特性，官方不建议生产使用，
    因此仅在 settings.dubbing_use_reviewed_csv=True 时启用，默认走自动模式。
    """
    import csv

    rows = [
        s for s in (reviewed_segments or [])
        if (s.get("target_text") or "").strip()
        and float(s.get("end", 0)) > float(s.get("start", 0))
    ]
    rows.sort(key=lambda s: float(s.get("start", 0)))
    if not rows:
        return None

    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["speaker", "start_time", "end_time", "transcription", "translation"])
        for s in rows:
            writer.writerow([
                "Speaker 1",
                f"{float(s.get('start', 0)):.5f}",
                f"{float(s.get('end', 0)):.5f}",
                (s.get("source_text") or "").strip(),
                (s.get("target_text") or "").strip(),
            ])
    return csv_path


def _create_job(client, video_path: Path, source_lang: str | None, target_lang: str,
                csv_path: Path | None):
    """创建配音任务，返回 (dubbing_id, expected_duration_sec)。带重试。"""
    src = (source_lang or "").strip() or "auto"  # 留空 = 自动识别源语言
    use_manual = csv_path is not None

    last_err: Exception | None = None
    for attempt in range(1, _CREATE_RETRIES + 1):
        try:
            with open(video_path, "rb") as vf:
                kwargs = dict(
                    file=vf,
                    target_lang=target_lang,
                    source_lang=src,
                    num_speakers=settings.dubbing_num_speakers,
                    watermark=settings.dubbing_watermark,
                    # 关键：默认保留背景音乐/音效（不丢弃背景音）
                    drop_background_audio=settings.dubbing_drop_background_audio,
                )
                if use_manual:
                    # 实验性：用校对译文驱动配音
                    with open(csv_path, "rb") as cf:
                        kwargs["csv_file"] = cf
                        kwargs["mode"] = "manual"
                        created = client.dubbing.create(**kwargs)
                else:
                    created = client.dubbing.create(**kwargs)

            dubbing_id = getattr(created, "dubbing_id", None)
            if not dubbing_id:
                raise RuntimeError("ElevenLabs 未返回 dubbing_id")
            expected = float(getattr(created, "expected_duration_sec", 0) or 0)
            return dubbing_id, expected
        except Exception as e:
            last_err = e
            print(
                f"[Dubbing][elevenlabs] 创建任务第 {attempt}/{_CREATE_RETRIES} 次失败: "
                f"{type(e).__name__}: {e}",
                flush=True,
            )
            time.sleep(2)
    raise RuntimeError(
        f"ElevenLabs 创建配音任务失败（已重试 {_CREATE_RETRIES} 次）："
        f"{type(last_err).__name__}: {last_err}。"
        f"请检查 ELEVENLABS_API_KEY、套餐是否支持文件配音、以及网络是否可访问 api.elevenlabs.io。"
    )


def _wait_until_done(client, dubbing_id: str, expected: float, progress_cb=None,
                     cancel_event=None) -> None:
    """轮询直到任务完成（status==dubbed），失败或超时则抛错。

    每个轮询周期开头检查 cancel_event：用户终止时抛出 GenerationCancelled，
    使一次很长的配音等待可在「一个轮询间隔内」被中断（保留原有超时逻辑）。
    """
    start = time.time()
    timeout = max(60, settings.dubbing_timeout_sec)
    interval = max(2, settings.dubbing_poll_interval_sec)
    deadline = start + timeout

    while True:
        if cancel_event is not None and cancel_event.is_set():
            from ..pipeline.runner import GenerationCancelled
            raise GenerationCancelled()

        meta = client.dubbing.get(dubbing_id)
        status = (getattr(meta, "status", "") or "").lower()

        if status == _DONE_STATUS:
            if progress_cb:
                progress_cb(100)
            return
        if status in _FAIL_STATUS:
            detail = getattr(meta, "error", None) or getattr(meta, "message", None) or "未知原因"
            raise RuntimeError(f"ElevenLabs 配音任务失败（status={status}）：{detail}")

        # 仍在处理：根据已耗时 / 预计时长估算一个 0~95 的进度
        if progress_cb:
            elapsed = time.time() - start
            base = expected if expected > 0 else 90.0
            pct = int(min(95.0, elapsed / max(base, 1.0) * 100.0))
            progress_cb(pct)

        if time.time() > deadline:
            raise RuntimeError(
                f"ElevenLabs 配音超时（>{timeout}s 仍未完成），dubbing_id={dubbing_id}。"
                f"可调大 DUBBING_TIMEOUT_SEC 或缩短视频后重试。"
            )
        time.sleep(interval)


def _download_audio(client, dubbing_id: str, target_lang: str, out_audio: Path) -> Path:
    """下载配音结果（流式 mp3/mp4），落临时文件后统一提取为音频 out_audio。"""
    out_audio.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_audio.parent / "dub_result.media"

    with open(tmp, "wb") as f:
        # audio.get 返回 Iterator[bytes]（流式 mp3 或 mp4）
        for chunk in client.dubbing.audio.get(dubbing_id, target_lang):
            if chunk:
                f.write(chunk)

    if not tmp.exists() or tmp.stat().st_size == 0:
        raise RuntimeError("ElevenLabs 配音结果下载为空")

    # 无论拿到的是 mp3（纯音频）还是 mp4（带视频），都提取/转码出音轨供合轨
    extract_audio_track(tmp, out_audio)
    if not out_audio.exists() or out_audio.stat().st_size == 0:
        raise RuntimeError("从配音结果提取音频失败（空文件）")
    return out_audio


def dub_audio(
    video_path: Path,
    source_lang: str | None,
    target_lang: str,
    out_audio: Path,
    *,
    reviewed_segments: list[dict] | None = None,
    progress_cb=None,
    cancel_event=None,
) -> Path:
    """对整段视频做 ElevenLabs Dubbing，产出本地化音轨 out_audio（保留原音色 + 背景音）。

    参数：
      video_path        原始视频文件。
      source_lang       源语言（iso639 代码），None/空 = 自动识别。
      target_lang       目标语言（iso639 代码，韩语 = "ko"）。
      out_audio         产出的音频文件路径（建议 .wav），供 mux 到原视频。
      reviewed_segments 校对后的口播片段（含 start/end/source_text/target_text）。
                        仅当 settings.dubbing_use_reviewed_csv=True 时用于 manual 模式；
                        否则忽略，走自动模式（ElevenLabs 自带 ASR+翻译+配音）。
      progress_cb       可选回调，progress_cb(pct:int)（0~100），供 runner 更新进度。
      cancel_event      可选 threading.Event；置位后轮询循环会抛 GenerationCancelled，
                        使长时间的配音等待可在一个轮询间隔内被用户终止。

    返回：out_audio 路径。失败抛 RuntimeError（runner 会据此置 status=error）。
    """
    if not (settings.elevenlabs_api_key or "").strip():
        raise RuntimeError(
            "未配置 ElevenLabs API Key。请在 backend/.env 中设置 ELEVENLABS_API_KEY 后再用 GENERATE_MODE=dubbing。"
        )
    if not Path(video_path).exists():
        raise RuntimeError(f"待配音的视频不存在：{video_path}")

    from elevenlabs.client import ElevenLabs

    client = ElevenLabs(api_key=settings.elevenlabs_api_key)

    # 实验性：用校对译文驱动配音（manual + CSV）。默认关闭，官方不建议生产使用。
    csv_path: Path | None = None
    if settings.dubbing_use_reviewed_csv:
        csv_path = _build_manual_csv(reviewed_segments or [], out_audio.parent / "dub_manual.csv")
        if csv_path is None:
            print("[Dubbing][elevenlabs] 无可用校对片段，回退自动模式", flush=True)

    mode_note = "manual(校对译文驱动)" if csv_path else "automatic(自带ASR+翻译)"
    print(
        f"[Dubbing][elevenlabs] 创建任务 src={source_lang or 'auto'} -> {target_lang} "
        f"mode={mode_note} watermark={settings.dubbing_watermark}",
        flush=True,
    )

    dubbing_id, expected = _create_job(client, Path(video_path), source_lang, target_lang, csv_path)
    print(f"[Dubbing][elevenlabs] dubbing_id={dubbing_id} 预计时长~{expected:.0f}s，开始轮询", flush=True)

    _wait_until_done(client, dubbing_id, expected, progress_cb=progress_cb,
                     cancel_event=cancel_event)
    print(f"[Dubbing][elevenlabs] 配音完成，下载结果 lang={target_lang}", flush=True)

    return _download_audio(client, dubbing_id, target_lang, Path(out_audio))
