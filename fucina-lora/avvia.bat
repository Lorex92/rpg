@echo off
cd /d "%~dp0"
title Fucina LoRA
if not exist venv-gui\Scripts\python.exe (
  echo Lancia prima installa.bat
  pause
  exit /b 1
)
venv-gui\Scripts\python app.py
pause
