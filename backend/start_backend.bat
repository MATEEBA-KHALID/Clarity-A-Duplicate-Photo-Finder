@echo off
cd /d %~dp0

.venv\Scripts\python.exe --version >nul 2>&1
if errorlevel 1 (
  if exist .venv (
    echo Found a broken Python environment. Removing it...
    rmdir /s /q .venv
  )
  echo Creating a new Python environment, please wait...
  python -m venv .venv
  if errorlevel 1 (
    echo Python was not found. Install Python 3.12 and tick "Add python.exe to PATH".
    pause
    exit /b 1
  )
)

call .venv\Scripts\activate
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo Installing the packages failed. Check your internet connection.
  pause
  exit /b 1
)

python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
pause
