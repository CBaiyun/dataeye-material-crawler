# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the Video Localizer one-click launcher.
#
# Build (ONEDIR, inside the backend venv):
#     cd backend
#     .venv\Scripts\python.exe -m pip install pyinstaller   (one-time)
#     .venv\Scripts\python.exe -m PyInstaller --clean --noconfirm launcher.spec
#
# Prereq: the frontend must already be built (frontend/dist exists):
#     cd frontend && npm install && npm run build
#
# Output: backend/dist/VideoLocalizer/VideoLocalizer.exe  (+ bundled deps & frontend/dist)
# After building, copy backend/.env next to the .exe (into the VideoLocalizer folder).
# NOTE: ASR/OCR models still download from the network on first run.

import os

from PyInstaller.utils.hooks import collect_all, collect_submodules

# SPECPATH is injected by PyInstaller and points at this spec's directory (backend/).
SPEC_DIR = SPECPATH
REPO_ROOT = os.path.abspath(os.path.join(SPEC_DIR, os.pardir))

datas = []
binaries = []
hiddenimports = []

# Bundle the built frontend so FastAPI can serve it in single-process mode.
frontend_dist = os.path.join(REPO_ROOT, "frontend", "dist")
if os.path.isdir(frontend_dist):
    datas.append((frontend_dist, os.path.join("frontend", "dist")))
else:
    raise SystemExit(
        "frontend/dist not found. Run `cd frontend && npm run build` before packaging."
    )

# Heavy / dynamically-imported ML & media packages: pull in their data files,
# binaries (native .dll/.pyd) and submodules so the frozen app finds them.
_collect_packages = [
    "faster_whisper",
    "ctranslate2",
    "rapidocr_onnxruntime",
    "onnxruntime",
    "edge_tts",
    "google.genai",
    "elevenlabs",
    "imageio_ffmpeg",
    "tokenizers",
    "huggingface_hub",
    "av",
]
for _pkg in _collect_packages:
    try:
        _d, _b, _h = collect_all(_pkg)
        datas += _d
        binaries += _b
        hiddenimports += _h
    except Exception as exc:  # optional dep not installed -> skip quietly
        print(f"[launcher.spec] skip collect_all({_pkg!r}): {exc}")

# uvicorn loads its loops/protocols/lifespan implementations dynamically.
hiddenimports += collect_submodules("uvicorn")
hiddenimports += [
    "app.main",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
]

block_cipher = None

a = Analysis(
    ["launcher.py"],
    pathex=[SPEC_DIR],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,  # ONEDIR mode (NOT onefile)
    name="VideoLocalizer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,  # keep console so users can see logs / close to stop
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="VideoLocalizer",
)
