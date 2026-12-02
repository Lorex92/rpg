@echo off
setlocal
cd /d "%~dp0"
title Fucina LoRA - installazione

where py >nul 2>nul
if errorlevel 1 goto nopy
py -3.10 --version >nul 2>nul
if errorlevel 1 goto nopy

if not exist sd-scripts\sdxl_train_network.py (
  echo [1/5] Scarico kohya sd-scripts v0.9.1...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://github.com/kohya-ss/sd-scripts/archive/refs/tags/v0.9.1.zip' -OutFile 'sd-scripts.zip'; Expand-Archive 'sd-scripts.zip' -DestinationPath '.' -Force; if (Test-Path 'sd-scripts') { Remove-Item 'sd-scripts' -Recurse -Force }; Rename-Item 'sd-scripts-0.9.1' 'sd-scripts'; Remove-Item 'sd-scripts.zip'"
  if not exist sd-scripts\sdxl_train_network.py goto fail
)

if not exist venv-train\Scripts\python.exe (
  echo [2/5] Creo l'ambiente di training...
  py -3.10 -m venv venv-train || goto fail
)
venv-train\Scripts\python -m pip install --upgrade pip
echo [3/5] Installo PyTorch con CUDA 12.1 (circa 2.5 GB, porta pazienza)...
venv-train\Scripts\python -m pip install torch==2.4.1 torchvision==0.19.1 --index-url https://download.pytorch.org/whl/cu121 || goto fail
echo [4/5] Installo le dipendenze di sd-scripts...
pushd sd-scripts
..\venv-train\Scripts\python -m pip install -r requirements.txt || (popd & goto fail)
popd
venv-train\Scripts\python -m pip install numpy==1.26.4 || goto fail

if not exist venv-gui\Scripts\python.exe (
  echo [5/5] Creo l'ambiente dell'interfaccia...
  py -3.10 -m venv venv-gui || goto fail
)
venv-gui\Scripts\python -m pip install --upgrade pip
venv-gui\Scripts\python -m pip install -r requirements-gui.txt || goto fail

echo.
echo Fatto. Ora lancia avvia.bat
pause
exit /b 0

:nopy
echo Serve Python 3.10 a 64 bit, installato con il "py launcher".
echo Scaricalo da https://www.python.org/downloads/release/python-31011/
echo (Windows installer 64-bit, spunta "Add python.exe to PATH") e rilancia questo file.
pause
exit /b 1

:fail
echo.
echo Qualcosa e andato storto, leggi l'errore qui sopra.
pause
exit /b 1
