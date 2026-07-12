# ============================================================
# VSR (video-subtitle-remover) GPU install script
# Target dir : G:\video-subtitle-remover
# GPU        : NVIDIA 4090 (CUDA 12.6)
# Python     : 3.12 (machine also has 3.14/3.11/3.10; 3.12 is the safe one)
# Usage      : powershell -ExecutionPolicy Bypass -File "G:\Cursor\dataeye-material-crawler\install_vsr.ps1"
# ============================================================
$ErrorActionPreference = "Stop"
$target = "G:\video-subtitle-remover"

Write-Host "==> [1/6] Checking git / python 3.12 ..." -ForegroundColor Cyan
git --version
py -3.12 --version

Write-Host "==> [2/6] Ensuring repo at $target ..." -ForegroundColor Cyan
if (-not (Test-Path "$target\backend\main.py")) {
    if ((Test-Path $target) -and (Get-ChildItem $target -Force | Measure-Object).Count -gt 0) {
        Write-Host "    $target exists but is not a valid VSR checkout. Removing it for a clean clone." -ForegroundColor Yellow
        Remove-Item -Recurse -Force $target
    }
    git clone https://github.com/YaoFANGUK/video-subtitle-remover.git $target
} else {
    Write-Host "    Valid checkout found, skipping clone." -ForegroundColor Yellow
}
Set-Location $target

Write-Host "==> [3/6] Creating isolated venv (vsrEnv, Python 3.12) ..." -ForegroundColor Cyan
if (-not (Test-Path ".\vsrEnv\Scripts\python.exe")) { py -3.12 -m venv vsrEnv }
$py = ".\vsrEnv\Scripts\python.exe"
& $py -m pip install --upgrade pip

Write-Host "==> [4/6] Installing PaddlePaddle-GPU 3.0.0 (CUDA 12.6) ..." -ForegroundColor Cyan
# If this index 404s, switch cu126 -> cu118 here AND in step 5.
& $py -m pip install paddlepaddle-gpu==3.0.0 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/

Write-Host "==> [5/6] Installing PyTorch 2.7.0 + torchvision (CUDA 12.6) ..." -ForegroundColor Cyan
& $py -m pip install torch==2.7.0 torchvision==0.22.0 --index-url https://download.pytorch.org/whl/cu126

Write-Host "==> [6/6] Installing remaining requirements ..." -ForegroundColor Cyan
& $py -m pip install -r requirements.txt

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host " VSR installed." -ForegroundColor Green
Write-Host " VSR_PYTHON = $target\vsrEnv\Scripts\python.exe"
Write-Host " VSR_MAIN   = $target\backend\main.py"
Write-Host ""
Write-Host " Quick GPU test (put a short clip as test.mp4 in this folder):"
Write-Host "   & `"$target\vsrEnv\Scripts\python.exe`" backend\main.py -i test.mp4 -o out.mp4 --inpaint-mode sttn-auto"
Write-Host "============================================================" -ForegroundColor Green
