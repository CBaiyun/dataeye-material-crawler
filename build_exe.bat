@echo off
REM ============================================================
REM  Build a real .exe (ONE-TIME, heavy) with PyInstaller.
REM  Produces: backend\dist\VideoLocalizer\VideoLocalizer.exe
REM
REM  Prereqs (do these first):
REM    1) Build the frontend:   cd frontend ^&^& npm install ^&^& npm run build
REM    2) Backend venv exists:  backend\.venv  (Python 3.11, deps installed)
REM  This script installs PyInstaller into the venv if missing, then builds.
REM ============================================================
setlocal enableextensions
chcp 65001 >nul
cd /d "%~dp0backend"

echo === Building Video Localizer .exe (ONEDIR, one-time, heavy) ===
echo.

if not exist "..\frontend\dist\index.html" (
    echo [ERROR] frontend\dist\index.html not found.
    echo         Build the frontend first:
    echo           cd frontend ^&^& npm install ^&^& npm run build
    goto :fail
)

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Backend venv not found at backend\.venv
    goto :fail
)

echo Checking PyInstaller...
call ".venv\Scripts\python.exe" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo PyInstaller not installed. Installing into the venv ^(one-time^)...
    call ".venv\Scripts\python.exe" -m pip install pyinstaller
    if errorlevel 1 (
        echo [ERROR] Failed to install PyInstaller.
        goto :fail
    )
)

echo Running PyInstaller ^(this can take several minutes^)...
call ".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm launcher.spec
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed. See the log above.
    goto :fail
)

echo.
echo ============================================================
echo  Build complete!
echo  Run:  backend\dist\VideoLocalizer\VideoLocalizer.exe
echo  IMPORTANT: copy backend\.env into the VideoLocalizer folder
echo             (next to VideoLocalizer.exe) so API keys load.
echo  Note: ASR/OCR models still download on first run (network needed).
echo ============================================================
echo.
pause
exit /b 0

:fail
echo.
echo Build failed. See the messages above.
pause
exit /b 1
