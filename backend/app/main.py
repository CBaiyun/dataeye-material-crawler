import logging
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api.projects import router as projects_router
from .config import ensure_dirs
from .db import init_db

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="视频多语言本地化工具 (Phase 1)")

# CORS 保持 allow_origins=["*"]：开发模式（vite @5173 经 /api 代理）继续可用；
# 单进程/一键模式下前后端同源（都在 :8123），CORS 不影响。
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup():
    ensure_dirs()
    init_db()


@app.get("/api/health")
def health():
    return {"ok": True}


# 先注册所有 /api 路由，再挂载静态前端，确保静态挂载不会遮蔽 /api/* 与 /docs。
app.include_router(projects_router)


def _find_frontend_dist() -> Path | None:
    """定位已构建的前端目录 frontend/dist（含 index.html）。

    兼容三种运行形态：
    - 源码/开发：仓库根 repo_root/frontend/dist；
    - PyInstaller onedir（打包 exe）：随包数据放在 _MEIPASS/frontend/dist；
    - 兜底：可执行文件同级目录下的 frontend/dist。
    找不到则返回 None（开发模式下交由 vite dev server 提供前端）。
    """
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "frontend" / "dist")
        candidates.append(Path(sys.executable).resolve().parent / "frontend" / "dist")
    # 源码布局：backend/app/main.py -> parents[2] == 仓库根
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "frontend" / "dist")
    for c in candidates:
        if (c / "index.html").is_file():
            return c
    return None


def _mount_frontend() -> None:
    """若存在已构建前端，则以单进程模式在根路径 / 提供前端（含 SPA 回退）。

    - /assets/* 走 StaticFiles，带正确的 content-type 与缓存语义；
    - 其余非 /api、非 /docs 的 GET 请求：命中真实静态文件则直接返回，
      否则回退到 index.html，以支持 react-router 的客户端路由（如 /project/:id）。
    - 不存在 frontend/dist 时跳过挂载（开发模式仍用 vite），并打印提示。
    """
    dist = _find_frontend_dist()
    if dist is None:
        logger.info(
            "[frontend] 未发现 frontend/dist，跳过静态挂载（开发模式请用 `npm run dev`；"
            "一键/打包模式请先在 frontend 下执行 `npm run build`）。"
        )
        return

    index_file = dist / "index.html"
    assets_dir = dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    # 不纳入 OpenAPI，避免污染 /docs；只接管 GET。
    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        # 双保险：即便路由顺序变化也绝不接管 API 与文档路径。
        if full_path.startswith("api") or full_path.startswith("docs") or full_path in (
            "openapi.json",
            "redoc",
        ):
            raise HTTPException(status_code=404, detail="Not Found")
        if full_path:
            candidate = (dist / full_path).resolve()
            # 防目录穿越：仅返回 dist 目录内的真实文件，否则回退 index.html。
            if candidate.is_file() and dist.resolve() in candidate.parents:
                return FileResponse(str(candidate))
        return FileResponse(str(index_file))

    logger.info("[frontend] 单进程模式：已从 %s 挂载前端到 / （访问 http://localhost:8123）", dist)


_mount_frontend()
