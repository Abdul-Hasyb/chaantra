@echo off
setlocal
cd /d "%~dp0"
echo === Chaantra setup ===

where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo FFmpeg not found - installing it with winget...
  winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
  echo.
  echo FFmpeg installed. CLOSE this window and run setup.bat again so Windows sees it.
  pause
  exit /b
)

where deno >nul 2>nul
if errorlevel 1 (
  echo Installing Deno - yt-dlp needs it to read YouTube formats...
  winget install --id DenoLand.Deno -e --accept-source-agreements --accept-package-agreements
)

rem Chaantra needs Python 3.12: newer versions like 3.14/3.15 have no ready-made
rem packages yet for Whisper, PyTorch and friends. uv downloads 3.12 just for this
rem folder - your normal Python is not touched.
if exist .venv\Scripts\python.exe (
  .venv\Scripts\python.exe -c "import sys; sys.exit(0 if sys.version_info[:2]==(3,12) else 1)"
  if errorlevel 1 (
    echo Removing the old environment - it was built with the wrong Python version...
    rmdir /s /q .venv
  )
)

if not exist .venv\Scripts\python.exe (
  echo Getting uv, a small tool that fetches Python 3.12...
  python -m pip install --user --upgrade uv || (echo Could not install uv. & pause & exit /b)
  python -m uv venv .venv --python 3.12 --seed || (echo Could not create the Python 3.12 environment. & pause & exit /b)
)

call .venv\Scripts\activate.bat
python -c "import sys; print('Using Python', sys.version.split()[0])"
python -m pip install --upgrade pip

echo Installing PyTorch with CUDA for your GTX 1650...
python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126
if errorlevel 1 (
  echo CUDA build failed - installing the CPU build instead - slower, still works.
  python -m pip install torch torchvision
)

echo Installing Chaantra requirements...
python -m pip install -r requirements.txt || (echo Install failed - see the error above. & pause & exit /b)

if not exist config.yaml copy config.example.yaml config.yaml >nul
python -c "import torch, faster_whisper; print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none (CPU mode)'); print('faster-whisper', faster_whisper.__version__)"
echo.
echo === Done. Next: read README.md step 2 and 3, then double-click run_app.bat ===
pause
