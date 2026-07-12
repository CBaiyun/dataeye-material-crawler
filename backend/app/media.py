"""ffmpeg / ffprobe 工具封装，使用 imageio-ffmpeg 自带的二进制，免系统安装。"""
import json
import shutil
import subprocess
import time
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFilter, ImageStat

from .config import settings

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def _run(args: list[str]) -> str:
    proc = subprocess.run(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg 执行失败：\n{' '.join(args)}\n{proc.stderr[-2000:]}")
    return proc.stdout


def _terminate(proc: subprocess.Popen) -> None:
    """尽力终止子进程：先 terminate，超时再 kill（镜像 erase.py 的取消模式）。"""
    try:
        proc.terminate()
        proc.wait(timeout=10)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _run_cancelable(args: list[str], cancel_event=None) -> None:
    """像 _run 那样跑 ffmpeg，但可被取消，且边读边消费 stderr 避免管道塞满死锁。

    - 用 Popen 启动，合并 stderr→stdout，逐行读取 ffmpeg 的进度输出；
    - 每个读循环检查一次 cancel_event，置位则终止子进程并抛 GenerationCancelled；
    - 失败（非 0 退出码）抛 RuntimeError，附带尾部日志。
    """
    proc = subprocess.Popen(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    lines: list[str] = []
    assert proc.stdout is not None
    while True:
        if cancel_event is not None and cancel_event.is_set():
            _terminate(proc)
            # 延迟导入避免与 runner 形成模块级循环依赖
            from .pipeline.runner import GenerationCancelled

            raise GenerationCancelled()
        line = proc.stdout.readline()
        if line == "":
            if proc.poll() is not None:
                break
            time.sleep(0.1)
            continue
        lines.append(line)
        # ffmpeg 进度刷屏可能很长，只保留尾部，避免内存增长
        if len(lines) > 4000:
            del lines[:2000]

    rc = proc.wait()
    if rc != 0:
        tail = "".join(lines)[-2000:]
        raise RuntimeError(f"ffmpeg 执行失败：\n{' '.join(args)}\n{tail}")


def probe_duration(video_path: Path) -> float:
    """用 ffmpeg 解析时长（不依赖 ffprobe）。"""
    proc = subprocess.run(
        [FFMPEG, "-i", str(video_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    out = proc.stderr
    # 形如 Duration: 00:01:23.45,
    import re

    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", out)
    if not m:
        return 0.0
    h, mm, ss = m.groups()
    return int(h) * 3600 + int(mm) * 60 + float(ss)


def probe_fps(video_path: Path) -> float:
    """用 ffmpeg 解析帧率，返回 fps（浮点）。解析失败时回退 30.0。"""
    proc = subprocess.run(
        [FFMPEG, "-i", str(video_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    out = proc.stderr
    import re

    for line in out.splitlines():
        if " Video: " not in line:
            continue
        m = re.search(r"(\d+(?:\.\d+)?)\s*fps", line)
        if m:
            return float(m.group(1))
        m = re.search(r"(\d+(?:\.\d+)?)\s*tbr", line)
        if m:
            return float(m.group(1))
        m = re.search(r"(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)", line)
        if m:
            num, den = float(m.group(1)), float(m.group(2))
            if den > 0:
                return num / den
    return 30.0


def probe_dimensions(video_path: Path) -> tuple[int, int]:
    """用 ffmpeg 解析视频分辨率，返回 (宽, 高)。供 Phase 2 把归一化 bbox 还原成像素坐标用。"""
    proc = subprocess.run(
        [FFMPEG, "-i", str(video_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    out = proc.stderr
    import re

    # 只在 Video 流那一行里找 “<宽>x<高>”，避免误匹配 SAR/DAR。
    for line in out.splitlines():
        if " Video: " in line:
            m = re.search(r"(\d{2,5})x(\d{2,5})", line)
            if m:
                return int(m.group(1)), int(m.group(2))
    # 兜底：全局再找一次
    m = re.search(r"\b(\d{2,5})x(\d{2,5})\b", out)
    if m:
        return int(m.group(1)), int(m.group(2))
    raise RuntimeError("无法解析视频分辨率（ffmpeg 输出里未找到 WxH）")


def extract_audio(video_path: Path, out_wav: Path) -> Path:
    """抽取单声道 16k wav，便于 ASR。"""
    _run([
        FFMPEG, "-y", "-i", str(video_path),
        "-vn", "-ac", "1", "-ar", "16000",
        "-f", "wav", str(out_wav),
    ])
    return out_wav


def extract_audio_track(in_path: Path, out_audio: Path) -> Path:
    """从任意音视频文件提取/转码音轨（立体声 44.1k），供合轨使用。

    与 extract_audio（单声道 16k，给 ASR 用）不同：这里保留立体声、较高采样率，
    用于把 ElevenLabs Dubbing 返回的「配音音频/视频」统一成可直接合轨的音频文件。
    输出格式由 out_audio 的扩展名决定（建议 .wav）。
    """
    _run([
        FFMPEG, "-y", "-i", str(in_path),
        "-vn", "-ac", "2", "-ar", "44100",
        str(out_audio),
    ])
    return out_audio


def extract_frames(video_path: Path, out_dir: Path, interval: float) -> list[tuple[float, Path]]:
    """按固定间隔抽帧，返回 [(时间戳, 帧文件)]。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    fps = 1.0 / max(interval, 0.2)
    pattern = out_dir / "frame_%05d.jpg"
    _run([
        FFMPEG, "-y", "-i", str(video_path),
        "-vf", f"fps={fps}",
        "-q:v", "3",
        str(pattern),
    ])
    frames = sorted(out_dir.glob("frame_*.jpg"))
    result = []
    for idx, f in enumerate(frames):
        ts = idx / fps
        result.append((ts, f))
    return result


def audio_duration(audio_path: Path) -> float:
    return probe_duration(audio_path)


def change_audio_tempo(in_audio: Path, out_audio: Path, factor: float) -> Path:
    """变速但不变调。factor>1 加快。atempo 单次区间 0.5~2.0，超出需级联。"""
    factor = max(0.5, min(factor, 100.0))
    filters = []
    f = factor
    while f > 2.0:
        filters.append("atempo=2.0")
        f /= 2.0
    while f < 0.5:
        filters.append("atempo=0.5")
        f /= 0.5
    filters.append(f"atempo={f:.4f}")
    _run([
        FFMPEG, "-y", "-i", str(in_audio),
        "-filter:a", ",".join(filters),
        str(out_audio),
    ])
    return out_audio


def build_voiceover_track(clips: list[tuple[float, Path]], total_duration: float, out_audio: Path) -> Path:
    """把若干 (起始时间, 音频片段) 摆到一条总时长的静音轨上。"""
    if not clips:
        # 输出一条静音轨
        _run([
            FFMPEG, "-y", "-f", "lavfi",
            "-i", f"anullsrc=r=44100:cl=stereo",
            "-t", f"{total_duration:.3f}",
            str(out_audio),
        ])
        return out_audio

    args = [FFMPEG, "-y", "-f", "lavfi", "-i",
            f"anullsrc=r=44100:cl=stereo"]
    for _, clip in clips:
        args += ["-i", str(clip)]

    filter_parts = []
    mix_inputs = ["[0:a]"]
    for i, (start, _) in enumerate(clips, start=1):
        delay_ms = int(max(0.0, start) * 1000)
        filter_parts.append(
            f"[{i}:a]aresample=44100,adelay={delay_ms}|{delay_ms}[a{i}]"
        )
        mix_inputs.append(f"[a{i}]")
    n = len(clips) + 1
    # 注意：自带 ffmpeg 为 4.2.2，amix 的 normalize 选项要 4.4+ 才有，这里不能用。
    # 改用默认 amix（会按输入数 1/n 衰减），再用 volume=n 补偿回原音量。
    # 配音片段基本不重叠，补偿后等于原音量；偶有重叠最多轻微削顶，可接受。
    filter_parts.append(
        "".join(mix_inputs)
        + f"amix=inputs={n}:duration=first:dropout_transition=0,volume={n}[out]"
    )
    filter_complex = ";".join(filter_parts)
    args += [
        "-filter_complex", filter_complex,
        "-map", "[out]",
        "-t", f"{total_duration:.3f}",
        str(out_audio),
    ]
    _run(args)
    return out_audio


def _overlay_active_at(overlays: list[dict], t: float) -> list[dict]:
    """返回在时刻 t 应显示的贴图（与旧 ffmpeg enable=between 一致：两端 inclusive）。"""
    return [
        ov for ov in overlays
        if float(ov.get("start", 0.0)) <= t <= float(ov.get("end", 0.0))
    ]


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    """sRGB 相对亮度 0~1，用于自适应字色/衬底色。"""
    r, g, b = (c / 255.0 for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _recolor_text_rgba(text: Image.Image, rgb: tuple[int, int, int]) -> Image.Image:
    """按 alpha 蒙版把文字 PNG 重着色（fused 模式自适应字色）。"""
    text = text.convert("RGBA")
    _, _, _, alpha = text.split()
    colored = Image.merge(
        "RGBA",
        (
            Image.new("L", text.size, rgb[0]),
            Image.new("L", text.size, rgb[1]),
            Image.new("L", text.size, rgb[2]),
            alpha,
        ),
    )
    return colored


def _feather_text_edges(text: Image.Image, radius: float = 1.2) -> Image.Image:
    """轻微模糊文字 alpha 边缘，避免「剪纸」感。"""
    if radius <= 0:
        return text
    text = text.copy()
    r, g, b, alpha = text.split()
    alpha = alpha.filter(ImageFilter.GaussianBlur(radius=radius))
    text.putalpha(alpha)
    return text


def _make_text_shadow(
    text: Image.Image,
    *,
    blur_radius: float = 4,
    opacity: float = 0.55,
) -> Image.Image:
    """从文字 alpha 生成柔和黑色投影层（与文字同尺寸）。"""
    _, _, _, alpha = text.split()
    shadow = Image.new("RGBA", text.size, (0, 0, 0, int(max(0.0, min(1.0, opacity)) * 255)))
    shadow.putalpha(alpha)
    if blur_radius > 0:
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    return shadow


def _apply_fused_overlay(
    frame: Image.Image,
    ov: dict,
    text_png: Image.Image,
) -> Image.Image:
    """单张贴图：逐帧采样背景 → 圆角模糊衬底 → 自适应字色 + 阴影 → 贴回。"""
    x = int(round(ov["x"]))
    y = int(round(ov["y"]))
    tw, th = text_png.size

    blur_px = max(1, settings.overlay_backdrop_blur)
    pad = max(8, blur_px + 4)
    fx1 = max(0, x - pad)
    fy1 = max(0, y - pad)
    fx2 = min(frame.width, x + tw + pad)
    fy2 = min(frame.height, y + th + pad)
    pw, ph = fx2 - fx1, fy2 - fy1
    if pw <= 0 or ph <= 0:
        return frame

    patch = frame.crop((fx1, fy1, fx2, fy2)).convert("RGBA")

    sample = patch.copy()
    if blur_px > 0:
        sample = sample.filter(ImageFilter.GaussianBlur(radius=blur_px))
    stat = ImageStat.Stat(sample.convert("RGB"))
    avg = tuple(int(v) for v in stat.mean[:3])
    scene_lum = _relative_luminance(avg)

    if scene_lum >= 0.5:
        panel_rgb = tuple(max(0, int(c * 0.52)) for c in avg)
    else:
        panel_rgb = tuple(min(255, int(c + (255 - c) * 0.28)) for c in avg)

    opacity = max(0.0, min(1.0, settings.overlay_backdrop_opacity))
    corner = min(max(0, settings.overlay_backdrop_radius), pw // 2, ph // 2)
    panel = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    panel_draw = ImageDraw.Draw(panel)
    panel_draw.rounded_rectangle(
        [0, 0, pw - 1, ph - 1],
        radius=corner,
        fill=(*panel_rgb, int(opacity * 255)),
    )
    panel_alpha = panel.split()[3].filter(ImageFilter.GaussianBlur(radius=2))
    panel.putalpha(panel_alpha)

    panel_lum = _relative_luminance(panel_rgb)
    text_rgb = (255, 255, 255) if panel_lum < 0.45 else (26, 26, 26)

    text = _recolor_text_rgba(text_png, text_rgb)
    text = _feather_text_edges(text, 1.2)
    tx, ty = x - fx1, y - fy1

    composed = Image.alpha_composite(patch, panel)

    if settings.overlay_shadow:
        shadow = _make_text_shadow(text, blur_radius=4, opacity=0.55)
        composed.paste(shadow, (tx + 2, ty + 3), shadow)

    composed.paste(text, (tx, ty), text)
    frame.paste(composed, (fx1, fy1))
    return frame


def _composite_frame(
    base: Image.Image,
    active: list[dict],
    png_cache: dict[Path, Image.Image],
    *,
    style: str = "fused",
) -> Image.Image:
    """把若干透明 PNG 按坐标贴到一帧上。style=fused 时逐帧融合背景。"""
    if not active:
        return base
    frame = base.convert("RGBA")
    if style == "flat":
        for ov in active:
            png_path = Path(ov["png"])
            overlay_img = png_cache[png_path]
            frame.paste(overlay_img, (int(round(ov["x"])), int(round(ov["y"]))), overlay_img)
        return frame.convert("RGB")

    for ov in active:
        png_path = Path(ov["png"])
        frame = _apply_fused_overlay(frame, ov, png_cache[png_path])
    return frame.convert("RGB")


def overlay_text_images(
    video_path: Path,
    overlays: list[dict],
    out_path: Path,
    *,
    cancel_event=None,
    overlay_style: str | None = None,
) -> Path:
    """把若干透明 PNG 按「时间区间」叠加到视频上（Phase 2 译文贴图）。

    overlays: [{"png": Path, "x": int, "y": int, "start": float, "end": float}, ...]

    实现：Pillow 逐帧合成（ffmpeg 仅负责抽帧与重编码）。
    旧方案在 ffmpeg 4.2.2 下单 pass 串 ~88 个 overlay 滤镜，每帧要过整条滤镜链，CPU
    开销 O(帧数×贴图数)，40s 视频可跑数小时且几乎无进度输出；逐帧合成是 O(帧数×当时活跃贴图数)，
    常见稀疏贴图下可在数分钟内完成，并每 N 帧打印进度。
    """
    overlays = [o for o in overlays if o.get("png") and Path(o["png"]).exists()]
    total = len(overlays)
    style = (overlay_style or settings.overlay_style or "fused").lower()
    if style not in ("flat", "fused"):
        style = "fused"
    print(
        f"[overlay] 合成译文贴图：共 {total} 张贴图，风格={style}",
        flush=True,
    )

    if total == 0:
        print("[overlay] 无可用贴图，直接转码输出（passthrough）", flush=True)
        _run_cancelable([
            FFMPEG, "-y", "-i", str(video_path),
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            str(out_path),
        ], cancel_event)
        return out_path

    out_path = Path(out_path)
    video_path = Path(video_path)
    video_duration = probe_duration(video_path)
    if video_duration <= 0:
        video_duration = max((float(o.get("end", 0.0)) for o in overlays), default=0.0)

    fps = probe_fps(video_path)
    fps = max(1.0, fps)
    total_frames = max(1, int(round(video_duration * fps)))

    frames_dir = out_path.parent / f".overlay_frames_{out_path.stem}"
    if frames_dir.exists():
        shutil.rmtree(frames_dir, ignore_errors=True)
    frames_dir.mkdir(parents=True, exist_ok=True)

    pattern = frames_dir / "frame_%06d.jpg"
    print(
        f"[overlay] 提取视频帧（fps={fps:.3f}，约 {total_frames} 帧）…",
        flush=True,
    )
    extract_args = [
        FFMPEG, "-y", "-i", str(video_path),
    ]
    if video_duration > 0:
        extract_args += ["-t", f"{video_duration:.3f}"]
    extract_args += [
        "-an",
        "-vf", f"fps={fps:.6f}",
        "-q:v", "2",
        "-f", "image2",
        str(pattern),
    ]

    try:
        _run_cancelable(extract_args, cancel_event)

        frame_files = sorted(frames_dir.glob("frame_*.jpg"))
        if not frame_files:
            raise RuntimeError("[overlay] 抽帧失败：未生成任何帧文件")
        total_frames = len(frame_files)

        png_cache: dict[Path, Image.Image] = {}
        for ov in overlays:
            png_path = Path(ov["png"])
            if png_path not in png_cache:
                png_cache[png_path] = Image.open(png_path).convert("RGBA")

        print(f"[overlay] 逐帧合成贴图（共 {total_frames} 帧）…", flush=True)
        log_every = max(1, total_frames // 20)
        composited = 0

        for idx, frame_path in enumerate(frame_files, start=1):
            if cancel_event is not None and cancel_event.is_set():
                from .pipeline.runner import GenerationCancelled

                raise GenerationCancelled()

            t = (idx - 1) / fps
            active = _overlay_active_at(overlays, t)
            if active:
                with Image.open(frame_path) as im:
                    out_im = _composite_frame(im, active, png_cache, style=style)
                    out_im.save(frame_path, quality=95)
                composited += 1

            if idx == 1 or idx == total_frames or idx % log_every == 0:
                pct = int(100 * idx / total_frames)
                print(f"[overlay] 帧 {idx}/{total_frames} ({pct}%)", flush=True)

        print(
            f"[overlay] 逐帧合成完成（{composited}/{total_frames} 帧有贴图），编码输出…",
            flush=True,
        )
        encode_args = [
            FFMPEG, "-y",
            "-framerate", f"{fps:.6f}",
            "-i", str(pattern),
            "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p",
            str(out_path),
        ]
        _run_cancelable(encode_args, cancel_event)
    finally:
        shutil.rmtree(frames_dir, ignore_errors=True)

    print(f"[overlay] 合成完成 → {out_path.name}", flush=True)
    return out_path


def mux_video(video_path: Path, audio_path: Path, subtitle_path: Path | None, out_path: Path) -> Path:
    """替换音轨；如有字幕则烧录。"""
    args = [FFMPEG, "-y", "-i", str(video_path), "-i", str(audio_path)]
    if subtitle_path and subtitle_path.exists():
        # libass 在 Windows 下路径需转义
        sub = str(subtitle_path).replace("\\", "/").replace(":", "\\:")
        args += [
            "-vf", f"subtitles='{sub}'",
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest", str(out_path),
        ]
    else:
        args += [
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest", str(out_path),
        ]
    _run(args)
    return out_path
