"""流水线编排：在后台线程里跑处理(process)与生成(generate)两个阶段。"""
import json
import threading
import traceback
from pathlib import Path

from ..config import settings, project_dir, resolve_voice_engine
from ..db import SessionLocal
from ..media import (
    build_voiceover_track,
    extract_audio,
    extract_frames,
    mux_video,
    probe_duration,
)
from ..models import Project, Segment
from . import asr, classify, ocr, subtitles, translate, tts


class GenerationCancelled(Exception):
    """用户主动终止处理/生成时抛出，用于把任务收尾为「可恢复的终止态」而非错误态。"""


# 进程内取消信号注册表：project_id -> Event。后台 worker 在各检查点轮询该 Event，
# API 线程只需把对应 Event 置位即可（即便 worker 正阻塞在某次网络调用，也会在下一个
# 检查点被拾取）。用锁保护字典的并发读写。
_cancel_events: dict[str, threading.Event] = {}
_cancel_lock = threading.Lock()


def _register_cancel(project_id: str) -> threading.Event:
    """为某次后台任务登记一个全新的取消 Event（覆盖旧的）。"""
    ev = threading.Event()
    with _cancel_lock:
        _cancel_events[project_id] = ev
    return ev


def _clear_cancel(project_id: str) -> None:
    """worker 退出时清理自己的取消 Event。"""
    with _cancel_lock:
        _cancel_events.pop(project_id, None)


def request_cancel(project_id: str) -> bool:
    """供 API 调用：若该项目有在跑的后台任务，则置位其取消信号。返回是否成功置位。"""
    with _cancel_lock:
        ev = _cancel_events.get(project_id)
    if ev is None:
        return False
    ev.set()
    return True


def _check_cancel(ev: threading.Event | None) -> None:
    """检查点：若取消信号已置位则抛出 GenerationCancelled，让 worker 干净退出。"""
    if ev is not None and ev.is_set():
        raise GenerationCancelled()


def _finalize_cancelled(db, project_id: str) -> None:
    """把被终止的任务收尾为可恢复的终止态。

    - 已有片段（generate 全程、process 写完片段后）：回到 review，stage=已终止，
      用户可继续校对并重新点「生成」。
    - 尚无片段（process 早期被终止）：置为 error，stage=已终止，给出明确提示。
    两种情况都不删除源视频或已写入的片段。
    """
    project = db.get(Project, project_id)
    if not project:
        return
    has_segments = (
        db.query(Segment).filter(Segment.project_id == project_id).count() > 0
    )
    if has_segments:
        _set(db, project, status="review", stage="已终止", progress=0, error="")
    else:
        _set(db, project, status="error", stage="已终止", progress=0,
             error="已手动终止处理")


def _set(db, project: Project, *, status=None, stage=None, progress=None, error=None):
    if status is not None:
        project.status = status
    if stage is not None:
        project.stage = stage
    if progress is not None:
        project.progress = progress
    if error is not None:
        project.error = error
    db.commit()


def video_path(project: Project) -> Path:
    return project_dir(project.id) / project.video_filename


def run_process(project_id: str) -> None:
    db = SessionLocal()
    cancel_ev = _register_cancel(project_id)
    try:
        project = db.get(Project, project_id)
        if not project:
            return
        pdir = project_dir(project_id)
        vpath = video_path(project)

        _check_cancel(cancel_ev)
        _set(db, project, status="processing", stage="解析视频", progress=5)
        duration = probe_duration(vpath)
        project.duration = duration
        db.commit()

        _check_cancel(cancel_ev)
        _set(db, project, stage="抽取音频", progress=15)
        wav = extract_audio(vpath, pdir / "audio.wav")

        _check_cancel(cancel_ev)
        _set(db, project, stage="口播转写(ASR)", progress=30)
        voiceover = asr.transcribe(wav)

        _check_cancel(cancel_ev)
        _set(db, project, stage="抽帧", progress=45)
        frames = extract_frames(vpath, pdir / "frames", settings.ocr_frame_interval)

        _check_cancel(cancel_ev)
        _set(db, project, stage="画面文字识别(OCR)", progress=60)
        ocr_events = ocr.detect_screen_text(frames)

        _check_cancel(cancel_ev)
        _set(db, project, stage="文字分类", progress=70)
        ocr_events = classify.classify_ocr_events(ocr_events, voiceover)

        all_segments = voiceover + ocr_events

        _check_cancel(cancel_ev)
        _set(db, project, stage="翻译", progress=80)
        all_segments = translate.translate_segments(all_segments, project.target_lang)

        _check_cancel(cancel_ev)
        _set(db, project, stage="写入校对数据", progress=92)
        # 排序：先按时间，再按类型
        all_segments.sort(key=lambda s: (s.get("start", 0), s.get("type", "")))
        for idx, s in enumerate(all_segments):
            seg = Segment(
                project_id=project.id,
                type=s.get("type", "voiceover"),
                source_text=s.get("source_text", ""),
                target_text=s.get("target_text", ""),
                start=s.get("start", 0.0),
                end=s.get("end", 0.0),
                bbox_json=json.dumps(s["bbox"]) if s.get("bbox") else None,
                style_json=json.dumps({"position": s["position"]}) if s.get("position") else None,
                order_index=idx,
                status="auto",
            )
            db.add(seg)
        db.commit()

        _set(db, project, status="review", stage="待人工校对", progress=100)
    except GenerationCancelled:
        print(f"[runner] 处理已被用户终止 project={project_id}", flush=True)
        try:
            _finalize_cancelled(db, project_id)
        except Exception:
            pass
    except Exception as e:
        traceback.print_exc()
        try:
            project = db.get(Project, project_id)
            if project:
                _set(db, project, status="error", stage="处理失败",
                     error=f"{type(e).__name__}: {e}")
        except Exception:
            pass
    finally:
        _clear_cancel(project_id)
        db.close()


def _run_ui_text_replace(
    db, project, cancel_ev, vpath, pdir, seg_dicts,
    inpaint_mode=None, overlay_font=None, overlay_style=None,
) -> Path:
    """Phase 2：抹除画面原文 + 贴译文，返回「替换后的视频」路径（尚未合音轨）。

    步骤：选出待替换片段 → VSR 抹除（GPU，subprocess）→ Pillow 排版译文 PNG →
    ffmpeg 按时间区间叠加。任何一步前都检查取消信号。延迟导入 erase/overlay，
    使 ui_text_replace 关闭时这些模块（及其副作用）完全不被触碰。
    """
    from ..media import overlay_text_images, probe_dimensions
    from . import erase, overlay

    # 选出要替换的片段：ui/subtitle 类型、未跳过、有译文、有 bbox。
    repl = [
        s for s in seg_dicts
        if s.get("type") in ("ui", "subtitle")
        and not s.get("skip")
        and (s.get("target_text") or "").strip()
        and s.get("bbox")
    ]
    if not repl:
        # 没有可替换的画面文字：直接用原视频（后续只合音轨）。
        return vpath

    # 配置校验（缺 VSR 配置则给出清晰错误，不会污染 Phase 1）。
    erase.ensure_vsr_available()

    _check_cancel(cancel_ev)
    vw, vh = probe_dimensions(vpath)
    regions = [erase.bbox_to_region(s["bbox"], vw, vh) for s in repl]

    _check_cancel(cancel_ev)
    _set(db, project, stage="抹除画面原文(VSR/GPU)", progress=75)
    erased = erase.erase_text_regions(
        vpath, regions, pdir / "erased.mp4",
        cancel_event=cancel_ev, inpaint_mode=inpaint_mode,
    )

    _check_cancel(cancel_ev)
    _set(db, project, stage="排版译文贴图", progress=88)
    # 译文字体按次覆盖（可选）；空时 render_overlays 内部回退 settings.overlay_font_path。
    placements = overlay.render_overlays(
        repl, vw, vh, pdir / "overlays",
        font_path=overlay_font, overlay_style=overlay_style,
    )

    _check_cancel(cancel_ev)
    _set(db, project, stage="合成译文贴图", progress=92)
    overlaid = overlay_text_images(
        erased, placements, pdir / "overlaid.mp4",
        cancel_event=cancel_ev, overlay_style=overlay_style,
    )
    return overlaid


def run_generate(
    project_id: str,
    inpaint_mode: str | None = None,
    overlay_font: str | None = None,
    overlay_style: str | None = None,
    voice_engine: str | None = None,
) -> None:
    # 把「配音工具」按次选择解析成 (generate_mode, tts_provider) 覆盖；None 时回退 settings 默认。
    # 注意：不修改全局 settings，所有覆盖都作为本次线程内的局部变量传递，避免并发生成相互污染。
    ov_mode, ov_provider = resolve_voice_engine(voice_engine)
    effective_generate_mode = (ov_mode or settings.generate_mode or "tts").lower()
    effective_tts_provider = ov_provider or settings.tts_provider
    db = SessionLocal()
    cancel_ev = _register_cancel(project_id)
    try:
        project = db.get(Project, project_id)
        if not project:
            return
        pdir = project_dir(project_id)
        vpath = video_path(project)

        _check_cancel(cancel_ev)
        _set(db, project, status="generating", stage="准备生成", progress=5, error="")

        seg_dicts = [
            {
                "id": s.id,
                "type": s.type,
                "source_text": s.source_text or "",
                "target_text": s.target_text or "",
                "start": s.start or 0.0,
                "end": s.end or 0.0,
                "skip": bool(s.skip),
                # Phase 2 画面替换需要 bbox（归一化 [x,y,w,h]，可能为 None）
                "bbox": json.loads(s.bbox_json) if s.bbox_json else None,
            }
            for s in project.segments
        ]

        out_path = pdir / "output.mp4"
        mode = effective_generate_mode

        if mode == "dubbing":
            # ===== 混合模式：ElevenLabs Dubbing 配音（保留原音色+BGM）+ 画面字幕烧录 =====
            from ..providers import dubbing_elevenlabs

            def _dub_cb(pct: int) -> None:
                # 把 0~100 的配音进度映射到整体 25~70 区间
                _set(db, project, stage="ElevenLabs 配音中", progress=25 + int(pct * 0.45))

            _check_cancel(cancel_ev)
            _set(db, project, stage="ElevenLabs 配音中", progress=25)
            voiceover_segs = [
                s for s in seg_dicts if s.get("type") == "voiceover" and not s.get("skip")
            ]
            dubbed_audio = pdir / "dubbed.wav"
            dubbing_elevenlabs.dub_audio(
                vpath,
                project.source_lang or None,
                project.target_lang,
                dubbed_audio,
                reviewed_segments=voiceover_segs,
                progress_cb=_dub_cb,
                cancel_event=cancel_ev,
            )

            # 本地化音轨 = 配音音轨；后续统一做（可选的画面替换 +）烧录/合成。
            localized_audio = dubbed_audio
        else:
            # ===== 默认模式：逐段 TTS 配音（原有行为，未改动）=====
            _check_cancel(cancel_ev)
            _set(db, project, stage="生成配音(TTS)", progress=25)
            tts_dir = pdir / "tts"
            # 把按次选择的 TTS provider 作为显式参数传入（不改全局 settings）；
            # None 时 synth_voiceover 内部回退 settings.tts_provider。
            seg_dicts = tts.synth_voiceover(
                seg_dicts, tts_dir, cancel_event=cancel_ev,
                provider_name=effective_tts_provider,
            )

            # 回填 tts_path 到 DB
            tts_map = {s["id"]: s.get("tts_path") for s in seg_dicts}
            for s in project.segments:
                if tts_map.get(s.id):
                    s.tts_path = tts_map[s.id]
            db.commit()

            _check_cancel(cancel_ev)
            _set(db, project, stage="合成配音轨", progress=55)
            duration = project.duration or probe_duration(vpath)
            clips = [
                (s["start"], Path(s["tts_path"]))
                for s in seg_dicts
                if s.get("tts_path") and Path(s["tts_path"]).exists()
            ]
            clips.sort(key=lambda c: c[0])
            voice_track = build_voiceover_track(clips, duration, pdir / "voiceover.wav")

            # 本地化音轨 = 逐段配音轨；后续统一做（可选的画面替换 +）烧录/合成。
            localized_audio = voice_track

        # ===== 统一收尾：画面字幕烧录 vs Phase 2 画面内替换 =====
        # build_srt 仅选 subtitle 类型（口播已在配音/TTS 音轨里，不烧录 voiceover）。
        _check_cancel(cancel_ev)
        _set(db, project, stage="生成字幕", progress=72)
        srt = subtitles.build_srt(seg_dicts, pdir / "subs.srt")

        if settings.ui_text_replace:
            # —— Phase 2（默认关闭）：抹除画面原文 + 贴韩文译文 ——
            # 决策：开启替换时「不」烧录 SRT。SRT 内容仅来自 subtitle 类型的画面字幕，
            # 而这些（连同 ui 角标）现在都改为「帧内替换」，再烧 SRT 会与贴图重叠；
            # 口播是音频（配音/TTS），本就不作为字幕烧录。故 ui_text_replace=True 时不传字幕。
            base_video = _run_ui_text_replace(
                db, project, cancel_ev, vpath, pdir, seg_dicts,
                inpaint_mode=inpaint_mode, overlay_font=overlay_font,
                overlay_style=overlay_style,
            )
            _check_cancel(cancel_ev)
            _set(db, project, stage="烧录与合成", progress=94)
            mux_video(base_video, localized_audio, None, out_path)
        else:
            # —— Phase 1 原行为：把本地化音轨合到原视频 + 烧录画面字幕 ——
            _check_cancel(cancel_ev)
            _set(db, project, stage="烧录与合成", progress=85)
            mux_video(vpath, localized_audio, srt, out_path)

        project.output_filename = "output.mp4"
        _set(db, project, status="done", stage="已完成", progress=100)
    except GenerationCancelled:
        print(f"[runner] 生成已被用户终止 project={project_id}", flush=True)
        # 尽力清理半成品输出（不动源视频/片段）
        try:
            partial = project_dir(project_id) / "output.mp4"
            if partial.exists():
                partial.unlink()
        except Exception:
            pass
        try:
            _finalize_cancelled(db, project_id)
        except Exception:
            pass
    except Exception as e:
        traceback.print_exc()
        try:
            project = db.get(Project, project_id)
            if project:
                _set(db, project, status="error", stage="生成失败",
                     error=f"{type(e).__name__}: {e}")
        except Exception:
            pass
    finally:
        _clear_cancel(project_id)
        db.close()


def start_process(project_id: str) -> None:
    threading.Thread(target=run_process, args=(project_id,), daemon=True).start()


def start_generate(
    project_id: str,
    inpaint_mode: str | None = None,
    overlay_font: str | None = None,
    overlay_style: str | None = None,
    voice_engine: str | None = None,
) -> None:
    # 在启动后台线程时把去字算法/译文字体/贴图风格/配音工具作为线程参数传入，避免在线程内依赖请求上下文。
    threading.Thread(
        target=run_generate,
        args=(project_id, inpaint_mode, overlay_font, overlay_style, voice_engine),
        daemon=True,
    ).start()
