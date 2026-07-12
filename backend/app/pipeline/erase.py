"""Phase 2 · 抹除画面原文（调用外部 VSR / video-subtitle-remover）。

VSR 跑在它自己的 CUDA 环境（4090）里，本模块只负责把它当成一个 CLI 子进程来调用：

    <vsr_python> <vsr_main> -i INPUT -o OUTPUT \
        -c YMIN YMAX XMIN XMAX [-c YMIN YMAX XMIN XMAX ...] \
        --inpaint-mode sttn-auto

要点（已对照 https://github.com/YaoFANGUK/video-subtitle-remover 当前 README 确认）：
- `-i/--input`、`-o/--output`
- `-c/--subtitle-area-coords YMIN YMAX XMIN XMAX`：像素坐标，可重复传入多个区域
- `--inpaint-mode {sttn-auto,sttn-det,lama,propainter,opencv}`，默认 sttn-auto

本模块刻意保持「可单独抽出来」：纯函数 erase_text_regions(video, regions, out)，
便于将来挪到独立的 GPU 队列 worker 里执行。不引入任何 torch/paddle/CUDA 依赖。
"""
import os
import subprocess
import time
from pathlib import Path

from ..config import settings


def _vsr_run_context() -> tuple[str | None, dict]:
    """计算调用 VSR 子进程时的工作目录与环境变量。

    关键修复：VSR 的 paddle-GPU 在做字幕检测时要加载 vsrEnv 里的 nvidia cuDNN/cuBLAS
    等 DLL，这些 DLL 互相依赖、靠 cwd/PATH 解析。用子进程在后端目录下启动时会找不到依赖
    （WinError 127「找不到指定的程序」），但手动 `cd 到 VSR 目录再跑` 就正常。所以这里：
      ① 把 cwd 设到 VSR 仓库根目录（与手动运行一致）；
      ② 把 vsrEnv 下 nvidia/*/bin、paddle/libs、Scripts 等 DLL 目录追加进 PATH。
    """
    main = (settings.vsr_main or "").strip()
    py = (settings.vsr_python or "").strip()
    cwd = str(Path(main).resolve().parent.parent) if main else None
    env = os.environ.copy()
    dll_dirs: list[str] = []
    if py:
        venv = Path(py).resolve().parent.parent  # vsrEnv 根目录
        site = venv / "Lib" / "site-packages"
        if site.exists():
            for nv_bin in (site / "nvidia").glob("*/bin"):
                if nv_bin.is_dir():
                    dll_dirs.append(str(nv_bin))
            for extra in (site / "paddle" / "libs", venv / "Scripts", venv):
                if extra.exists():
                    dll_dirs.append(str(extra))
    if dll_dirs:
        env["PATH"] = os.pathsep.join(dll_dirs) + os.pathsep + env.get("PATH", "")
    return cwd, env


def ensure_vsr_available() -> None:
    """校验 VSR 配置（仅在 ui_text_replace=True 真正要用时调用）。配置缺失/路径不存在则报清晰错误。"""
    py = (settings.vsr_python or "").strip()
    main = (settings.vsr_main or "").strip()
    if not py or not main:
        raise RuntimeError(
            "UI_TEXT_REPLACE=true 已开启画面文字替换，但未配置 VSR。请在 backend/.env 设置 "
            "VSR_PYTHON（VSR 自带环境的 python.exe）与 VSR_MAIN（VSR 的 backend/main.py 路径）。"
        )
    if not Path(py).exists():
        raise RuntimeError(f"VSR_PYTHON 路径不存在：{py}")
    if not Path(main).exists():
        raise RuntimeError(f"VSR_MAIN 路径不存在：{main}")


def bbox_to_region(
    bbox: list[float],
    video_w: int,
    video_h: int,
    pad_px: int | None = None,
) -> tuple[int, int, int, int]:
    """归一化 bbox [x, y, w, h] → VSR 像素区域 (YMIN, YMAX, XMIN, XMAX)。

    OCR 的 bbox 为「左上角归一化坐标 + 归一化宽高」（见 providers/ocr_rapidocr._box_to_pos）：
        x = x0/W, y = y0/H, w = (x1-x0)/W, h = (y1-y0)/H
    这里乘回视频宽高得到像素框，再向四周外扩 pad_px 以确保完全覆盖原文，最后裁剪到画面内。
    """
    if not bbox or len(bbox) != 4:
        raise ValueError(f"非法 bbox：{bbox!r}")
    pad = settings.vsr_region_pad_px if pad_px is None else pad_px
    x, y, w, h = bbox
    xmin = int(round(x * video_w)) - pad
    xmax = int(round((x + w) * video_w)) + pad
    ymin = int(round(y * video_h)) - pad
    ymax = int(round((y + h) * video_h)) + pad

    xmin = max(0, min(xmin, video_w - 1))
    xmax = max(0, min(xmax, video_w))
    ymin = max(0, min(ymin, video_h - 1))
    ymax = max(0, min(ymax, video_h))
    # 保证非空区域
    if xmax <= xmin:
        xmax = min(video_w, xmin + 1)
    if ymax <= ymin:
        ymax = min(video_h, ymin + 1)
    return ymin, ymax, xmin, xmax


def _terminate(proc: subprocess.Popen) -> None:
    try:
        proc.terminate()
        proc.wait(timeout=10)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def erase_text_regions(
    video_path: Path,
    regions: list[tuple[int, int, int, int]],
    out_path: Path,
    *,
    cancel_event=None,
    inpaint_mode: str | None = None,
) -> Path:
    """对给定像素区域调用 VSR 抹除原文，产出去字幕视频。失败抛 RuntimeError（含 VSR 输出）。

    regions: [(YMIN, YMAX, XMIN, XMAX), ...]（像素）。空列表时直接复制源视频作为「已抹除」结果。
    cancel_event: threading.Event；置位时终止 VSR 进程并抛 GenerationCancelled。
    inpaint_mode: 去字算法（按次覆盖）；省略时回退到 settings.vsr_inpaint_mode。
    这是整条链路里唯一的 GPU 重活，已做成可单独调用的函数（队列 worker 友好）。
    """
    ensure_vsr_available()

    out_path = Path(out_path)
    if not regions:
        import shutil

        shutil.copyfile(str(video_path), str(out_path))
        return out_path

    mode = (inpaint_mode or "").strip() or settings.vsr_inpaint_mode
    cmd = [
        settings.vsr_python,
        settings.vsr_main,
        "-i", str(video_path),
        "-o", str(out_path),
        "--inpaint-mode", mode,
    ]
    for (ymin, ymax, xmin, xmax) in regions:
        cmd += ["-c", str(ymin), str(ymax), str(xmin), str(xmax)]

    cwd, env = _vsr_run_context()
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        cwd=cwd,
        env=env,
    )

    lines: list[str] = []
    assert proc.stdout is not None
    while True:
        if cancel_event is not None and cancel_event.is_set():
            _terminate(proc)
            # 延迟导入避免与 runner 形成模块级循环依赖
            from .runner import GenerationCancelled

            raise GenerationCancelled()
        line = proc.stdout.readline()
        if line == "":
            if proc.poll() is not None:
                break
            time.sleep(0.1)
            continue
        lines.append(line)

    rc = proc.wait()
    tail = "".join(lines)[-4000:]
    if rc != 0:
        raise RuntimeError(f"VSR 抹除画面原文失败（退出码 {rc}）：\n{tail}")
    if not out_path.exists():
        raise RuntimeError(f"VSR 执行结束但未生成输出文件：{out_path}\n{tail}")
    return out_path
