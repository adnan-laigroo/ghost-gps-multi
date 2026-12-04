@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>&1
if errorlevel 1 (
  echo Python 3.11 is required. Install it from https://www.python.org/downloads/windows/ and enable Add Python to PATH.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv
  if errorlevel 1 goto failed
)

.venv\Scripts\python.exe -c "import flask, pymobiledevice3" >nul 2>&1
if errorlevel 1 (
  .venv\Scripts\python.exe -m pip install --upgrade pip
  if errorlevel 1 goto failed
  .venv\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 goto failed
)

set GHOSTGPS_OPEN_BROWSER=1
.venv\Scripts\python.exe src\ghost_multi_app.py
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo Setup or app launch failed. Check that Python 3.11 and classic iTunes are installed, then try again.
pause
exit /b 1
