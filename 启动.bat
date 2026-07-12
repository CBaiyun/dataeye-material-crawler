@echo off
REM ============================================================
REM  Video Localizer - One-Click Launcher (Windows)
REM  Double-click this file to build (if needed) + start the app.
REM  Single-process mode: FastAPI serves the built frontend, so
REM  only ONE server runs and the UI lives at http://localhost:8123
REM ============================================================
setlocal enableextensions
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================================
echo   Video Localizer - One-Click Launcher
echo ============================================================
echo.

REM --- 1) Ensure the frontend is built (frontend\dist\index.html) ---
if exist "frontend\dist\index.html" (
    echo [1/3] Frontend already built. Skipping build.
) else (
    echo [1/3] Frontend not built yet. Building once...
    if not exist "frontend\node_modules" (
        echo       Installing frontend dependencies ^(npm install^)...
        pushd frontend
        call npm install
        if errorlevel 1 (
            popd
            echo [ERROR] npm install failed. Is Node.js installed and on PATH?
            goto :fail
        )
        popd
    )
    echo       Building frontend ^(npm run build^)...
    pushd frontend
    call npm run build
    if errorlevel 1 (
        popd
        echo [ERROR] npm run build failed.
        goto :fail
    )
    popd
)
echo.

REM --- 2) Check the backend venv ---
if not exist "backend\.venv\Scripts\python.exe" (
    echo [ERROR] Backend venv not found at backend\.venv
    echo         Create it once:
    echo           cd backend ^&^& python -m venv .venv ^&^& .venv\Scripts\activate ^&^& pip install -r requirements.txt
    goto :fail
)

REM --- 3) Start the backend WITHOUT --reload, cwd = backend (so .env loads) ---
echo [2/3] Starting backend at http://localhost:8123 ...
pushd backend
start "Video Localizer Backend" ".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8123
popd

REM --- 4) Wait a moment, then open the default browser ---
echo [3/3] Opening browser...
timeout /t 4 /nobreak >nul
start "" "http://localhost:8123"

echo.
echo The app is running. The backend opened in a separate window.
echo Close that backend window to stop the server.
echo.
pause
exit /b 0

:fail
echo.
echo Launch failed. See the messages above.
pause
exit /b 1
