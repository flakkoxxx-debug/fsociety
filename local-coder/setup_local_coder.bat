@echo off
rem Local Coder installer for Windows. Run from the cloned folder (double-click or from cmd).
title Local Coder setup
set "SRC=%~dp0"
set "APP=%USERPROFILE%\LocalCoder"
set "MODEL=huihui_ai/qwen2.5-coder-abliterate:7b"

echo === 1/5 Checking Python ===
where python >nul 2>&1
if errorlevel 1 (
  echo Python not found. Installing with winget...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  echo Python installed. Open a NEW Command Prompt and run this file again.
  pause
  exit /b 1
)

echo === 2/5 Checking Ollama ===
set "PATH=%PATH%;%LOCALAPPDATA%\Programs\Ollama"
where ollama >nul 2>&1
if errorlevel 1 (
  echo Ollama not found. Installing with winget...
  winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
  set "PATH=%PATH%;%LOCALAPPDATA%\Programs\Ollama"
)

echo === 3/5 Starting Ollama and downloading the model ===
curl -s http://127.0.0.1:11434/api/tags >nul 2>&1
if errorlevel 1 (
  start "" /b ollama serve >nul 2>&1
  timeout /t 5 /nobreak >nul
)
ollama pull %MODEL%
if errorlevel 1 (
  echo.
  echo Model download failed. Check the exact name at ollama.com/search
  echo then change MODEL at the top of this file and run it again.
  pause
  exit /b 1
)

echo === 4/5 Copying app files to %APP% ===
if not exist "%APP%" mkdir "%APP%"
copy /y "%SRC%app.py" "%APP%\app.py" >nul
if errorlevel 1 (
  echo Could not copy app.py. Run this file from the repository folder.
  pause
  exit /b 1
)

echo === 5/5 Launching Local Coder ===
cd /d "%APP%"
set "LOCAL_CODER_MODEL=%MODEL%"
python app.py
pause
exit /b 0
