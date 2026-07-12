import shutil
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..config import project_dir, settings, voice_engine_options
from ..db import get_db
from ..fonts import list_korean_fonts
from ..models import Project, Segment
from ..pipeline import runner
from ..schemas import GenerateRequest, ProjectDetailOut, ProjectOut, SegmentUpdate

router = APIRouter(prefix="/api", tags=["projects"])

ALLOWED_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}


@router.get("/fonts")
def list_fonts():
    """返回本机可用、且大概率可显示韩文的译文字体列表（默认字体排第一）。

    前端「生成本地化视频」时按次选择译文字体（Phase 2 译文贴图用）；
    防御式：目录缺失也至少返回默认字体一项。
    """
    return {"fonts": list_korean_fonts()}


@router.get("/voice-engines")
def list_voice_engines():
    """返回「配音工具」可选项 {value,label,available}。

    前端「生成本地化视频」时按次选择配音工具（覆盖 .env 的 GENERATE_MODE / TTS_PROVIDER 默认）；
    available 依据所需 Key 是否已配置（elevenlabs/dubbing→ELEVENLABS_API_KEY，
    gemini→GEMINI_API_KEY，openai→OPENAI_API_KEY，edge 永远可用）。
    """
    return {"voice_engines": voice_engine_options()}


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    rows = db.query(Project).order_by(Project.created_at.desc()).all()
    return [ProjectOut.from_orm_project(p) for p in rows]


@router.post("/projects", response_model=ProjectOut)
async def create_project(
    file: UploadFile = File(...),
    name: str | None = Form(None),
    target_lang: str = Form("ko"),
    db: Session = Depends(get_db),
):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, f"不支持的视频格式：{ext or '未知'}")

    project = Project(
        name=name or (file.filename or "未命名"),
        video_filename="source" + ext,
        source_lang=settings.source_lang,
        target_lang=target_lang or "ko",
        status="created",
    )
    db.add(project)
    db.commit()
    db.refresh(project)

    pdir = project_dir(project.id)
    dest = pdir / project.video_filename
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    runner.start_process(project.id)
    return ProjectOut.from_orm_project(project)


@router.get("/projects/{project_id}", response_model=ProjectDetailOut)
def get_project(project_id: str, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "项目不存在")
    return ProjectDetailOut.from_orm_project(project)


@router.patch("/projects/{project_id}/segments/{segment_id}")
def update_segment(
    project_id: str,
    segment_id: str,
    payload: SegmentUpdate,
    db: Session = Depends(get_db),
):
    seg = db.get(Segment, segment_id)
    if not seg or seg.project_id != project_id:
        raise HTTPException(404, "片段不存在")
    if payload.target_text is not None:
        seg.target_text = payload.target_text
    if payload.type is not None:
        if payload.type not in ("voiceover", "subtitle", "ui"):
            raise HTTPException(400, "非法分类")
        seg.type = payload.type
    if payload.skip is not None:
        seg.skip = payload.skip
    if payload.status is not None:
        seg.status = payload.status
    db.commit()
    return {"ok": True}


@router.post("/projects/{project_id}/generate", response_model=ProjectOut)
def generate(
    project_id: str,
    payload: GenerateRequest | None = Body(default=None),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "项目不存在")
    if project.status not in ("review", "done", "error"):
        raise HTTPException(400, f"当前状态({project.status})不可生成")
    # 去字算法 / 译文字体 / 配音工具按次覆盖（均可选）；省略/空时后台分别回退到
    # settings.vsr_inpaint_mode、settings.overlay_font_path、settings.generate_mode+tts_provider。
    inpaint_mode = payload.inpaint_mode if payload else None
    overlay_font = payload.overlay_font if payload else None
    overlay_style = payload.overlay_style if payload else None
    voice_engine = payload.voice_engine if payload else None
    runner.start_generate(
        project.id,
        inpaint_mode=inpaint_mode,
        overlay_font=overlay_font,
        overlay_style=overlay_style,
        voice_engine=voice_engine,
    )
    return ProjectOut.from_orm_project(project)


@router.post("/projects/{project_id}/cancel", response_model=ProjectOut)
def cancel(project_id: str, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "项目不存在")
    if project.status not in ("processing", "generating"):
        raise HTTPException(409, f"当前状态({project.status})不可终止")
    # 仅置位取消信号；后台 worker 在下一个检查点拾取并把任务收尾为终止态。
    # 即便对应 worker 不在（如进程重启后），也直接把状态收敛为可恢复的终止态。
    if not runner.request_cancel(project.id):
        has_segments = bool(project.segments)
        if has_segments:
            project.status, project.stage, project.progress, project.error = (
                "review", "已终止", 0, "",
            )
        else:
            project.status, project.stage, project.progress, project.error = (
                "error", "已终止", 0, "已手动终止处理",
            )
        db.commit()
    db.refresh(project)
    return ProjectOut.from_orm_project(project)


@router.get("/projects/{project_id}/video")
def get_source_video(project_id: str, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "项目不存在")
    path = project_dir(project_id) / project.video_filename
    if not path.exists():
        raise HTTPException(404, "视频不存在")
    return FileResponse(str(path))


@router.get("/projects/{project_id}/download")
def download_output(project_id: str, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project or not project.output_filename:
        raise HTTPException(404, "成品未生成")
    path = project_dir(project_id) / project.output_filename
    if not path.exists():
        raise HTTPException(404, "成品文件不存在")
    return FileResponse(str(path), filename=f"{project.name}_{project.target_lang}.mp4")


@router.delete("/projects/{project_id}")
def delete_project(project_id: str, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "项目不存在")
    db.delete(project)
    db.commit()
    import shutil as _sh
    _sh.rmtree(project_dir(project_id), ignore_errors=True)
    return {"ok": True}
